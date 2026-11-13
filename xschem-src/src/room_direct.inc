/* Typed ROOM bridge, included after the neutral constructors in save.c. */
static rx_string room_string(const char *s)
{
  rx_string value = {s ? s : "", s ? strlen(s) : 0};
  return value;
}

/* Use the same escaping as save_ascii_string, without a document text stream. */
static char *room_encode(const char *s)
{
  size_t i = 0; char *out;
  if(!s) s = "";
  out = my_malloc(_ALLOC_ID_, strlen(s) * 2 + 1);
  while(*s) {
    if(*s == '\\' || *s == '{' || *s == '}') out[i++] = '\\';
    out[i++] = *s++;
  }
  out[i] = 0; return out;
}

/* Mirror load_ascii_string for each counted string, without FILE or Tcl transport. */
static char *room_decode(rx_string s)
{
  size_t i, j = 0; char *out = my_malloc(_ALLOC_ID_, s.size + 1);
  for(i = 0; i < s.size; ++i) {
    if(s.data[i] == '\r') continue;
    if(s.data[i] == '\\' && i + 1 < s.size) ++i;
    out[j++] = s.data[i];
  }
  out[j] = 0; return out;
}

static int room_failure(rx_error *error, const char *message)
{
  rx_string detail = rx_error_message(error);
  Tcl_Obj *text = Tcl_NewStringObj(message, -1);
  if(detail.size) { Tcl_AppendToObj(text, ": ", 2); Tcl_AppendToObj(text, detail.data, detail.size); }
  Tcl_SetVar2Ex(interp, "room_native_error", NULL, text, TCL_GLOBAL_ONLY);
  info("%s\n", Tcl_GetString(text));
  Tcl_SetObjResult(interp, text);
  rx_error_free(error);
  return 0;
}

/* First pass validates external symbols and unsupported cases before clearing the drawing. */
static int room_receive(void *user, const rx_record *r)
{
  int install = *(int *)user, ok = 1;
  char *text = room_decode(r->text), *attrs = room_decode(r->attributes);
  const double *v = r->values;
  if(!install) {
    if(strchr("LBAP", r->kind) && r->layer >= cadlayers) {
      room_failure(NULL, "ROOM object uses an unavailable Xschem layer"); ok = 0;
    } else if(r->kind == 'C') {
      struct stat st; char *type = NULL;
      if(is_generator(text) || stat(abs_sym_path(text, ""), &st) || !S_ISREG(st.st_mode)) {
        info("ROOM symbol: %s\n", text);
        room_failure(NULL, "ROOM requires an existing external .sym; generators and ROOM-only symbols are unsupported"); ok = 0;
      } else {
        get_sym_type(text, &type, NULL, NULL, NULL);
        if(!type || !type[0] || !strcmp(type, "subcircuit")) {
          room_failure(NULL, "ROOM Phase 1 requires flat device symbols with a declared type; subcircuits are unsupported"); ok = 0;
        }
        my_free(_ALLOC_ID_, &type);
      }
      if(!strcmp(get_tok_value(attrs, "embed", 0), "true")) {
        room_failure(NULL, "Embedded symbols are unsupported for ROOM"); ok = 0;
      }
    }
  } else {
    switch(r->kind) {
    case 'v': set_version_string(attrs); break;
    case 'G': my_strdup2(_ALLOC_ID_, &xctx->schvhdlprop, attrs); break;
    case 'K': my_strdup2(_ALLOC_ID_, &xctx->schsymbolprop, attrs); break;
    case 'V': my_strdup2(_ALLOC_ID_, &xctx->schverilogprop, attrs); break;
    case 'S': my_strdup2(_ALLOC_ID_, &xctx->schprop, attrs); break;
    case 'E': my_strdup2(_ALLOC_ID_, &xctx->schtedaxprop, attrs); break;
    case 'F': my_strdup2(_ALLOC_ID_, &xctx->schspectreprop, attrs); break;
    case 'N': append_wire(v, attrs); break;
    case 'L': append_line(r->layer, v, attrs); break;
    case 'B': append_box(r->layer, v, attrs); break;
    case 'A': append_arc(r->layer, v, attrs); break;
    case 'P': append_polygon(r->layer, r->value_count / 2, v, attrs); break;
    case 'T': append_text(v, r->rotation, r->flip, text, attrs); break;
    case 'C': append_inst(v, r->rotation, r->flip, text, attrs); break;
    default: room_failure(NULL, "Unsupported ROOM object"); ok = 0;
    }
  }
  my_free(_ALLOC_ID_, &text); my_free(_ALLOC_ID_, &attrs); return ok;
}

static rx_document *room_prepare(const char *path)
{
  rx_document *doc = NULL; rx_error *error = NULL;
  int install = 0; Tcl_CmdInfo command;
  Tcl_UnsetVar(interp, "room_native_error", TCL_GLOBAL_ONLY);
  if(Tcl_GetCommandInfo(interp, "room_ensure_loaded", &command)) {
    room_failure(NULL, "Native ROOM and legacy room.tcl cannot run together; use a clean rcfile"); return NULL;
  }
  if(!rx_open(room_string(path), &doc, &error)) {
    room_failure(error, "Cannot open ROOM"); return NULL;
  }
  if(!rx_read(doc, room_string(""), room_receive, &install, &error)) {
    room_failure(error, "Cannot load ROOM (see symbol diagnostic above)"); rx_close(doc); return NULL;
  }
  return doc;
}

/* Capture only typed objects from xctx. Errors leave the document and dirty flag intact. */
static int room_emit(char kind, int layer, int rotation, int flip, const double *v, size_t n,
                     const char *text, const char *attributes)
{
  rx_error *error = NULL;
  char *t = room_encode(text), *a = room_encode(attributes);
  rx_record r = {kind, layer, rotation, flip, v, n, room_string(t), room_string(a)};
  int ok = rx_append(xctx->room_document, &r, &error);
  my_free(_ALLOC_ID_, &t); my_free(_ALLOC_ID_, &a);
  return ok ? 1 : room_failure(error, "Cannot stage ROOM object");
}

static int room_save(const char *name, int fast)
{
  int c, i, j; rx_error *error = NULL; struct stat st;
  char *header = NULL;
  const char *current = xctx->sch[xctx->currsch];
  if(!xctx->room_document || !current || strcmp(name, current) || strcmp(name, xctx->room_path))
    return room_failure(NULL, "ROOM Save As and creation are unsupported; save to the open ROOM document");
  for(i = 0; i < xctx->instances; ++i) {
    int check = 0;
    char *t = room_encode(xctx->inst[i].name), *a = room_encode(xctx->inst[i].prop_ptr);
    double v[] = {xctx->inst[i].x0, xctx->inst[i].y0};
    rx_record r = {'C', 0, xctx->inst[i].rot, xctx->inst[i].flip, v, 2, room_string(t), room_string(a)};
    int ok = room_receive(&check, &r);
    my_free(_ALLOC_ID_, &t); my_free(_ALLOC_ID_, &a);
    if(!ok) return 0;
  }
  if(!rx_begin(xctx->room_document, &error)) return room_failure(error, "Cannot stage ROOM");
  my_mstrcat(_ALLOC_ID_, &header, "xschem version=",
      get_tok_value(xctx->version_string, "version", 0), " file_version=", xctx->file_version,
      xctx->header_text && xctx->header_text[0] ? "\n" : "", xctx->header_text ? xctx->header_text : "", NULL);
  i = room_emit('v', 0, 0, 0, NULL, 0, NULL, header);
  my_free(_ALLOC_ID_, &header);
  if(!i) return 0;
  if(!room_emit('G', 0, 0, 0, NULL, 0, NULL, xctx->schvhdlprop) ||
     !room_emit('K', 0, 0, 0, NULL, 0, NULL, xctx->schsymbolprop) ||
     !room_emit('V', 0, 0, 0, NULL, 0, NULL, xctx->schverilogprop) ||
     !room_emit('S', 0, 0, 0, NULL, 0, NULL, xctx->schprop) ||
     !room_emit('F', 0, 0, 0, NULL, 0, NULL, xctx->schspectreprop) ||
     !room_emit('E', 0, 0, 0, NULL, 0, NULL, xctx->schtedaxprop)) return 0;
  for(c = 0; c < cadlayers; ++c) {
    for(i = 0; i < xctx->lines[c]; ++i) {
      xLine *p = &xctx->line[c][i]; double v[] = {p->x1,p->y1,p->x2,p->y2};
      if(!room_emit('L',c,0,0,v,4,NULL,p->prop_ptr)) return 0;
    }
    for(i = 0; i < xctx->rects[c]; ++i) {
      xRect *p = &xctx->rect[c][i]; double v[] = {p->x1,p->y1,p->x2,p->y2};
      if(!room_emit('B',c,0,0,v,4,NULL,p->prop_ptr)) return 0;
    }
    for(i = 0; i < xctx->arcs[c]; ++i) {
      xArc *p = &xctx->arc[c][i]; double v[] = {p->x,p->y,p->r,p->a,p->b};
      if(!room_emit('A',c,0,0,v,5,NULL,p->prop_ptr)) return 0;
    }
    for(i = 0; i < xctx->polygons[c]; ++i) {
      xPoly *p = &xctx->poly[c][i]; double *v = my_malloc(_ALLOC_ID_, p->points * 2 * sizeof(double));
      int ok;
      for(j = 0; j < p->points; ++j) { v[j*2] = p->x[j]; v[j*2+1] = p->y[j]; }
      ok = room_emit('P',c,0,0,v,p->points*2,NULL,p->prop_ptr);
      my_free(_ALLOC_ID_, &v); if(!ok) return 0;
    }
  }
  for(i = 0; i < xctx->wires; ++i) {
    xWire *p = &xctx->wire[i]; double v[] = {p->x1,p->y1,p->x2,p->y2};
    if(!room_emit('N',0,0,0,v,4,NULL,p->prop_ptr)) return 0;
  }
  for(i = 0; i < xctx->texts; ++i) {
    xText *p = &xctx->text[i]; double v[] = {p->x0,p->y0,p->xscale,p->yscale};
    if(!room_emit('T',0,p->rot,p->flip,v,4,p->txt_ptr,p->prop_ptr)) return 0;
  }
  for(i = 0; i < xctx->instances; ++i) {
    xInstance *p = &xctx->inst[i]; double v[] = {p->x0,p->y0};
    if(!room_emit('C',0,p->rot,p->flip,v,2,p->name,p->prop_ptr)) return 0;
  }
  if(!rx_commit(xctx->room_document, &error)) return room_failure(error, "Cannot save ROOM; editor edits retained");
  if(!stat(name, &st)) xctx->time_last_modify = st.st_mtime;
  xctx->warn_disk_file_modified = 1;
  xctx->saved_cur_undo_ptr = xctx->cur_undo_ptr;
  set_modify(fast ? 2 : 0);
  Tcl_UnsetVar(interp, "room_native_error", TCL_GLOBAL_ONLY);
  return 1;
}
