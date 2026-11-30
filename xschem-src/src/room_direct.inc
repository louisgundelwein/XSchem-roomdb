/* Object construction for the typed ROOM bridge. */
/* Append a parsed wire; for the typed ROOM loader. */
static void append_wire(const double *values, const char *attributes, uint64_t id)
{
    int i;
    xWire *ptr;

    check_wire_storage();
    i = xctx->wires;
    ptr = xctx->wire;
    ptr[i].x1 = values[0];
    ptr[i].y1 = values[1];
    ptr[i].x2 = values[2];
    ptr[i].y2 = values[3];
    ptr[i].prop_ptr = NULL;
    ptr[i].end1 = ptr[i].end2 = ptr[i].sel = 0;
    ptr[i].bus = 0.0;
    ptr[i].flags = 0;
    my_strdup2(_ALLOC_ID_, &ptr[i].prop_ptr, attributes);
    ORDER(ptr[i].x1, ptr[i].y1, ptr[i].x2, ptr[i].y2);
    ptr[i].bus = get_attr_val(get_tok_value(ptr[i].prop_ptr, "bus", 0));
    set_wire_flags(&ptr[i]);
    ptr[i].node = NULL;
    ptr[i].room_id = id;
    xctx->wires++;
}

/* Append a parsed line; for the typed ROOM loader. */
static void append_line(int c, const double *values, const char *attributes, uint64_t id)
{
    int i;
    xLine *ptr;
    const char *dash;
    check_line_storage(c);
    i = xctx->lines[c];
    ptr = xctx->line[c];
    ptr[i].x1 = values[0];
    ptr[i].y1 = values[1];
    ptr[i].x2 = values[2];
    ptr[i].y2 = values[3];
    ORDER(ptr[i].x1, ptr[i].y1, ptr[i].x2, ptr[i].y2);
    ptr[i].prop_ptr=NULL;
    ptr[i].sel=0;
    my_strdup2(_ALLOC_ID_, &ptr[i].prop_ptr, attributes);
    ptr[i].bus = get_attr_val(get_tok_value(ptr[i].prop_ptr, "bus", 0));
    dash = get_tok_value(ptr[i].prop_ptr,"dash",0);
    if(strcmp(dash, "")) {
      int d = atoi(dash);
      ptr[i].dash = (short)(d >= 0 ? d : 0);
    } else {
      ptr[i].dash = 0;
    }
    ptr[i].room_id = id;
    xctx->lines[c]++;
}

/* Append a parsed box; for the typed ROOM loader. */
static void append_box(int c, const double *values, const char *attributes, uint64_t id)
{
    int i;
    xRect *ptr;
    const char *attr, *fill_ptr;
    check_box_storage(c);
    i = xctx->rects[c];
    ptr = xctx->rect[c];
    ptr[i].x1 = values[0];
    ptr[i].y1 = values[1];
    ptr[i].x2 = values[2];
    ptr[i].y2 = values[3];
    RECTORDER(ptr[i].x1, ptr[i].y1, ptr[i].x2, ptr[i].y2);
    ptr[i].extraptr=NULL;
    ptr[i].prop_ptr=NULL;
    ptr[i].sel=0;
    my_strdup2(_ALLOC_ID_, &ptr[i].prop_ptr, attributes);
    ptr[i].bus = get_attr_val(get_tok_value(ptr[i].prop_ptr, "bus", 0));
    fill_ptr = get_tok_value(ptr[i].prop_ptr,"fill",0);
    if( !strcmp(fill_ptr, "full") )
      ptr[i].fill = 2;
    else if( !strboolcmp(fill_ptr, "false") )
      ptr[i].fill = 0;
    else
      ptr[i].fill = 1;
    attr = get_tok_value(ptr[i].prop_ptr,"dash",0);
    if(strcmp(attr, "")) {
      int d = atoi(attr);
      ptr[i].dash = (short)(d >= 0 ? d : 0);
    } else {
      ptr[i].dash = 0;
    }

    attr = get_tok_value(ptr[i].prop_ptr,"ellipse",0);
    if(strcmp(attr, "")) {
      int a;
      int b;
      if(sscanf(attr, "%d%*[ ,]%d", &a, &b) != 2) {
        a = 0;
        b = 360;
      }
      ptr[i].ellipse_a = a;
      ptr[i].ellipse_b = b;
    } else {
      ptr[i].ellipse_a = -1;
      ptr[i].ellipse_b = -1;
    }

    set_rect_flags(&xctx->rect[c][i]); /* set cached .flags bitmask from on attributes */
    ptr[i].room_id = id;
    xctx->rects[c]++;
}

/* Append a parsed arc; for the typed ROOM loader. */
static void append_arc(int c, const double *values, const char *attributes, uint64_t id)
{
    int i;
    xArc *ptr;
    const char *dash, *fill_ptr;
    check_arc_storage(c);
    i = xctx->arcs[c];
    ptr = xctx->arc[c];
    ptr[i].x = values[0];
    ptr[i].y = values[1];
    ptr[i].r = values[2];
    ptr[i].a = values[3];
    ptr[i].b = values[4];
    ptr[i].prop_ptr=NULL;
    ptr[i].sel=0;
    my_strdup2(_ALLOC_ID_, &ptr[i].prop_ptr, attributes);

    fill_ptr = get_tok_value(ptr[i].prop_ptr,"fill",0);
    if( !strcmp(fill_ptr, "full") )
      ptr[i].fill = 2; /* bit 1: solid fill (not stippled) */
    else if( !strboolcmp(fill_ptr, "true") )
      ptr[i].fill = 1;
    else
      ptr[i].fill = 0;
    dash = get_tok_value(ptr[i].prop_ptr,"dash",0);
    if(strcmp(dash, "")) {
      int d = atoi(dash);
      ptr[i].dash = (short)(d >= 0 ? d : 0);
    } else {
      ptr[i].dash = 0;
    }
    ptr[i].bus = get_attr_val(get_tok_value(ptr[i].prop_ptr, "bus", 0));
    ptr[i].room_id = id;
    xctx->arcs[c]++;
}

/* Append parsed text and initialize its cached rendering fields. */
static void append_text(const double *v, int rotation, int flip, const char *text, const char *attributes, uint64_t id)
{
  int i;
  check_text_storage(); i = xctx->texts;
  xctx->text[i].txt_ptr = NULL;
  my_strdup2(_ALLOC_ID_, &xctx->text[i].txt_ptr, text);
  xctx->text[i].x0 = v[0]; xctx->text[i].y0 = v[1];
  xctx->text[i].xscale = v[2]; xctx->text[i].yscale = v[3];
  xctx->text[i].rot = rotation; xctx->text[i].flip = flip;
  xctx->text[i].prop_ptr=NULL;
  xctx->text[i].font=NULL;
  xctx->text[i].floater_instname=NULL;
  xctx->text[i].floater_ptr=NULL;
  xctx->text[i].sel=0;
  my_strdup2(_ALLOC_ID_, &xctx->text[i].prop_ptr, attributes);
  set_text_flags(&xctx->text[i]);
  xctx->text[i].room_id = id;
  xctx->texts++;
}

/* Append an instance without interactive placement or undo side effects. */
static void append_inst(const double *v, int rotation, int flip, const char *name, const char *attributes, uint64_t id)
{
    int i = xctx->instances;
    check_inst_storage();
    xctx->inst[i].name = NULL;
    my_strdup2(_ALLOC_ID_, &xctx->inst[i].name, name[0] == '/' ? rel_sym_path(name) : name);
    xctx->inst[i].x0 = v[0]; xctx->inst[i].y0 = v[1];
    xctx->inst[i].rot = rotation; xctx->inst[i].flip = flip;
      xctx->inst[i].color=-10000;
      xctx->inst[i].sel=0;
      xctx->inst[i].ptr=-1; /*04112003 was 0 */
      xctx->inst[i].instname=NULL;
      xctx->inst[i].prop_ptr=NULL;
      xctx->inst[i].lab=NULL; /* assigned in link_symbols_to_instances */
      xctx->inst[i].node=NULL;

      my_strdup(_ALLOC_ID_, &xctx->inst[i].prop_ptr, attributes);

      set_inst_flags(&xctx->inst[i]);
      xctx->inst[i].room_id = id;
      dbg(2, ("load_inst(): n=%d name=%s prop=%s\n", i, xctx->inst[i].name? xctx->inst[i].name:"<NULL>",
               xctx->inst[i].prop_ptr? xctx->inst[i].prop_ptr:"<NULL>"));
      xctx->instances++;
}

/* Append polygon values and initialize selection and style fields. */
static void append_polygon(int c, int points, const double *v, const char *attributes, uint64_t id)
{
    int j, i; xPoly *ptr;
    const char *fill_ptr, *dash;
    check_polygon_storage(c); i = xctx->polygons[c]; ptr = xctx->poly[c];
    ptr[i].prop_ptr = NULL; ptr[i].sel = 0; ptr[i].points = points;
    ptr[i].x = my_calloc(_ALLOC_ID_, points, sizeof(double));
    ptr[i].y = my_calloc(_ALLOC_ID_, points, sizeof(double));
    ptr[i].selected_point = my_calloc(_ALLOC_ID_, points, sizeof(unsigned short));
    for(j = 0; j < points; ++j) { ptr[i].x[j] = v[j*2]; ptr[i].y[j] = v[j*2+1]; }
    my_strdup2(_ALLOC_ID_, &ptr[i].prop_ptr, attributes);
    fill_ptr = get_tok_value(ptr[i].prop_ptr,"fill",0);
    if( !strcmp(fill_ptr, "full") )
      ptr[i].fill = 2; /* bit 1: solid fill (not stippled) */
    else if( !strboolcmp(fill_ptr, "true") )
      ptr[i].fill = 1;
    else
      ptr[i].fill = 0;
    dash = get_tok_value(ptr[i].prop_ptr,"dash",0);
    if(strcmp(dash, "")) {
      int d = atoi(dash);
      ptr[i].dash = (short)(d >= 0 ? d : 0);
    } else {
      ptr[i].dash = 0;
    }
    ptr[i].bus = get_attr_val(get_tok_value(ptr[i].prop_ptr, "bus", 0));
    ptr[i].room_id = id;
    xctx->polygons[c]++;
}

/* Apply version and header fields for either document reader. */
static void set_version_string(const char *value)
{
  char *ptr = NULL, *ptr2;
  my_strdup2(_ALLOC_ID_, &xctx->version_string, value);
      if(xctx->version_string) {
        my_snprintf(xctx->file_version, S(xctx->file_version), "%s",
                    get_tok_value(xctx->version_string, "file_version", 0));


        if((ptr2 = strstr(xctx->version_string, "xschem")) && (ptr2 - xctx->version_string < 50)) {
          my_strdup2(_ALLOC_ID_, &ptr, subst_token(xctx->version_string, "xschem", NULL));
        }
        my_strdup2(_ALLOC_ID_, &ptr, subst_token(ptr, "version", NULL));
        my_strdup2(_ALLOC_ID_, &ptr, subst_token(ptr, "file_version", NULL));

        ptr2 = ptr;
        while(*ptr2 == ' ' || *ptr2 =='\t') ptr2++; /* strip leading spaces */
        if(*ptr2 == '\n') ptr2++; /* strip leading newline */
        my_strdup2(_ALLOC_ID_, &xctx->header_text, ptr2);
        my_free(_ALLOC_ID_,&ptr);
      }
}

/* Typed ROOM bridge. */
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

/* Decode counted strings exactly; save rejects CR rather than silently stripping it. */
static char *room_decode(rx_string s)
{
  size_t i, j = 0; char *out = my_malloc(_ALLOC_ID_, s.size + 1);
  for(i = 0; i < s.size; ++i) {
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

/* Open check, before the drawing is cleared: layers exist, symbols are flat external .sym files. */
static int room_check_record(void *user, const rx_record *r)
{
  int ok = 1;
  char *text = room_decode(r->text), *attrs = room_decode(r->attributes);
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
  if(!ok && user) *(int *)user = 1;
  my_free(_ALLOC_ID_, &text); my_free(_ALLOC_ID_, &attrs); return ok;
}

/* Install one checked record into the cleared drawing. */
static int room_install_record(void *user, const rx_record *r)
{
  int ok = 1;
  char *text = room_decode(r->text), *attrs = room_decode(r->attributes);
  const double *v = r->values;
  (void)user;
  switch(r->kind) {
  case 'v': set_version_string(attrs); break;
  case 'G': my_strdup2(_ALLOC_ID_, &xctx->schvhdlprop, attrs); break;
  case 'K': my_strdup2(_ALLOC_ID_, &xctx->schsymbolprop, attrs); break;
  case 'V': my_strdup2(_ALLOC_ID_, &xctx->schverilogprop, attrs); break;
  case 'S': my_strdup2(_ALLOC_ID_, &xctx->schprop, attrs); break;
  case 'E': my_strdup2(_ALLOC_ID_, &xctx->schtedaxprop, attrs); break;
  case 'F': my_strdup2(_ALLOC_ID_, &xctx->schspectreprop, attrs); break;
  case 'N': append_wire(v, attrs, r->id); break;
  case 'L': append_line(r->layer, v, attrs, r->id); break;
  case 'B': append_box(r->layer, v, attrs, r->id); break;
  case 'A': append_arc(r->layer, v, attrs, r->id); break;
  case 'P': append_polygon(r->layer, r->value_count / 2, v, attrs, r->id); break;
  case 'T': append_text(v, r->rotation, r->flip, text, attrs, r->id); break;
  case 'C': append_inst(v, r->rotation, r->flip, text, attrs, r->id); break;
  default: room_failure(NULL, "Unsupported ROOM object"); ok = 0;
  }
  my_free(_ALLOC_ID_, &text); my_free(_ALLOC_ID_, &attrs); return ok;
}

static rx_document *room_prepare(const char *path)
{
  rx_document *doc = NULL; rx_error *error = NULL;
  Tcl_CmdInfo command; int refused = 0;
  Tcl_UnsetVar(interp, "room_native_error", TCL_GLOBAL_ONLY);
  if(Tcl_GetCommandInfo(interp, "room_ensure_loaded", &command)) {
    room_failure(NULL, "Native ROOM and legacy room.tcl cannot run together; use a clean rcfile"); return NULL;
  }
  if(!rx_open(room_string(path), &doc, &error)) {
    room_failure(error, "Cannot open ROOM"); return NULL;
  }
  if(!rx_read(doc, room_string(""), room_check_record, &refused, &error)) {
    /* A refused record already reported its own reason. */
    if(refused) rx_error_free(error);
    else room_failure(error, "Cannot load ROOM");
    rx_close(doc); return NULL;
  }
  return doc;
}

/* Capture only typed objects from xctx. Errors leave the document and dirty flag intact. */
static int room_emit(char kind, int layer, int rotation, int flip, const double *v, size_t n,
                     const char *text, const char *attributes, uint64_t id)
{
  rx_error *error = NULL;
  char *t = room_encode(text), *a = room_encode(attributes);
  rx_record r = {kind, layer, rotation, flip, v, n, room_string(t), room_string(a), id};
  int ok = rx_append(xctx->room_document, &r, &error);
  my_free(_ALLOC_ID_, &t); my_free(_ALLOC_ID_, &a);
  return ok ? 1 : room_failure(error, "Cannot stage ROOM object");
}

/* Instance pins let ROOM keep a net's id and type through the pins it connects and store pins that
 * touch without a wire as Xschem connects them. Sent once after loading with net names, so ROOM
 * compares Xschem's pins with Xschem's on save, and when staging with the net the netlister gave
 * each pin (room_resolve_net_names ran prepare_netlist_structs). */
static int room_send_pins(int staged)
{
  rx_error *error = NULL; rx_pin *pins = NULL; size_t n = 0; int i, j, ok;
  if(!staged) prepare_netlist_structs(0);
  for(i = 0; i < xctx->instances; ++i) if(xctx->inst[i].ptr >= 0) {
    int rects = xctx->sym[xctx->inst[i].ptr].rects[PINLAYER];
    if(rects) my_realloc(_ALLOC_ID_, &pins, (n + rects) * sizeof(rx_pin));
    for(j = 0; j < rects; ++j, ++n) {
      const char *node = xctx->inst[i].node ? xctx->inst[i].node[j] : NULL;
      get_inst_pin_coord(i, j, &pins[n].x, &pins[n].y);
      pins[n].instance = (size_t)i;
      pins[n].net = room_string(node);
    }
  }
  ok = staged ? rx_append_pins(xctx->room_document, pins, n, &error)
              : rx_set_loaded_pins(xctx->room_document, pins, n, &error);
  my_free(_ALLOC_ID_, &pins);
  return ok ? 1 : room_failure(error, staged ? "Cannot stage ROOM pins" : "Cannot report loaded pins to ROOM");
}

/* Resolve net names as the netlister does, so wires carry the names Xschem shows (a join of D
 * and #net2 saves as D without a netlist run). A wire whose label was made up (#netN, or none)
 * and still is keeps it as last saved: Xschem renumbers made-up names on unrelated edits and
 * on every netlist run. */
static void room_resolve_net_names(void)
{
  int i;
  char **before = my_calloc(_ALLOC_ID_, xctx->wires + 1, sizeof(char *));
  for(i = 0; i < xctx->wires; ++i) my_strdup(_ALLOC_ID_, &before[i], xctx->wire[i].prop_ptr);
  xctx->prep_net_structs = xctx->prep_hi_structs = 0;
  prepare_netlist_structs(0);
  for(i = 0; i < xctx->wires; ++i) {
    const char *node = xctx->wire[i].node;
    char *saved = NULL, *old = NULL;
    rx_string attributes;
    my_strdup2(_ALLOC_ID_, &old, get_tok_value(before[i], "lab", 0));
    if((!node || node[0] == '#') && (!old[0] || old[0] == '#')) {
      if(rx_saved_attributes(xctx->room_document, xctx->wire[i].room_id, &attributes)) {
        char *decoded = room_decode(attributes);
        my_strdup2(_ALLOC_ID_, &saved, get_tok_value(decoded, "lab", 0));
        my_free(_ALLOC_ID_, &decoded);
      }
      if(saved && (!saved[0] || saved[0] == '#') && strcmp(saved, old))
        my_strdup(_ALLOC_ID_, &xctx->wire[i].prop_ptr, subst_token(before[i], "lab", saved));
      else
        my_strdup(_ALLOC_ID_, &xctx->wire[i].prop_ptr, before[i]);
    }
    my_free(_ALLOC_ID_, &saved);
    my_free(_ALLOC_ID_, &old);
    my_free(_ALLOC_ID_, &before[i]);
  }
  my_free(_ALLOC_ID_, &before);
}

static int room_save_checked(const char *name, int fast)
{
  int c, i, j; rx_error *error = NULL; struct stat st;
  char *header = NULL;
  const char *current = xctx->sch[xctx->currsch];
  if(!xctx->room_document || !current || strcmp(name, current) || strcmp(name, xctx->room_path))
    return room_failure(NULL, "ROOM Save As and creation are unsupported; save to the open ROOM document");
  if(xctx->room_ids_lost)
    return room_failure(NULL, "ROOM object ids were lost (a disk undo or the clipboard id file failed); reload the document before saving");
  for(i = 0; i < xctx->instances; ++i) {
    char *t = room_encode(xctx->inst[i].name), *a = room_encode(xctx->inst[i].prop_ptr);
    double v[] = {xctx->inst[i].x0, xctx->inst[i].y0};
    rx_record r = {'C', 0, xctx->inst[i].rot, xctx->inst[i].flip, v, 2, room_string(t), room_string(a)};
    int ok = room_check_record(NULL, &r);
    my_free(_ALLOC_ID_, &t); my_free(_ALLOC_ID_, &a);
    if(!ok) return 0;
  }
  room_resolve_net_names();
  if(!rx_begin(xctx->room_document, &error)) return room_failure(error, "Cannot stage ROOM");
  my_mstrcat(_ALLOC_ID_, &header, "xschem version=",
      get_tok_value(xctx->version_string, "version", 0), " file_version=", xctx->file_version,
      xctx->header_text && xctx->header_text[0] ? "\n" : "", xctx->header_text ? xctx->header_text : "", NULL);
  i = room_emit('v', 0, 0, 0, NULL, 0, NULL, header, 0);
  my_free(_ALLOC_ID_, &header);
  if(!i) return 0;
  if(!room_emit('G', 0, 0, 0, NULL, 0, NULL, xctx->schvhdlprop, 0) ||
     !room_emit('K', 0, 0, 0, NULL, 0, NULL, xctx->schsymbolprop, 0) ||
     !room_emit('V', 0, 0, 0, NULL, 0, NULL, xctx->schverilogprop, 0) ||
     !room_emit('S', 0, 0, 0, NULL, 0, NULL, xctx->schprop, 0) ||
     !room_emit('F', 0, 0, 0, NULL, 0, NULL, xctx->schspectreprop, 0) ||
     !room_emit('E', 0, 0, 0, NULL, 0, NULL, xctx->schtedaxprop, 0)) return 0;
  for(c = 0; c < cadlayers; ++c) {
    for(i = 0; i < xctx->lines[c]; ++i) {
      xLine *p = &xctx->line[c][i]; double v[] = {p->x1,p->y1,p->x2,p->y2};
      if(!room_emit('L',c,0,0,v,4,NULL,p->prop_ptr,p->room_id)) return 0;
    }
    for(i = 0; i < xctx->rects[c]; ++i) {
      xRect *p = &xctx->rect[c][i]; double v[] = {p->x1,p->y1,p->x2,p->y2};
      if(!room_emit('B',c,0,0,v,4,NULL,p->prop_ptr,p->room_id)) return 0;
    }
    for(i = 0; i < xctx->arcs[c]; ++i) {
      xArc *p = &xctx->arc[c][i]; double v[] = {p->x,p->y,p->r,p->a,p->b};
      if(!room_emit('A',c,0,0,v,5,NULL,p->prop_ptr,p->room_id)) return 0;
    }
    for(i = 0; i < xctx->polygons[c]; ++i) {
      xPoly *p = &xctx->poly[c][i]; double *v = my_malloc(_ALLOC_ID_, p->points * 2 * sizeof(double));
      int ok;
      for(j = 0; j < p->points; ++j) { v[j*2] = p->x[j]; v[j*2+1] = p->y[j]; }
      ok = room_emit('P',c,0,0,v,p->points*2,NULL,p->prop_ptr,p->room_id);
      my_free(_ALLOC_ID_, &v); if(!ok) return 0;
    }
  }
  for(i = 0; i < xctx->wires; ++i) {
    xWire *p = &xctx->wire[i]; double v[] = {p->x1,p->y1,p->x2,p->y2};
    if(!room_emit('N',0,0,0,v,4,NULL,p->prop_ptr,p->room_id)) return 0;
  }
  for(i = 0; i < xctx->texts; ++i) {
    xText *p = &xctx->text[i]; double v[] = {p->x0,p->y0,p->xscale,p->yscale};
    if(!room_emit('T',0,p->rot,p->flip,v,4,p->txt_ptr,p->prop_ptr,p->room_id)) return 0;
  }
  for(i = 0; i < xctx->instances; ++i) {
    xInstance *p = &xctx->inst[i]; double v[] = {p->x0,p->y0};
    if(!room_emit('C',0,p->rot,p->flip,v,2,p->name,p->prop_ptr,p->room_id)) return 0;
  }
  if(!room_send_pins(1)) return 0;
  if(!rx_commit(xctx->room_document, &error)) return room_failure(error, "Cannot save ROOM; editor edits retained");
  if(!stat(name, &st)) xctx->time_last_modify = st.st_mtime;
  xctx->warn_disk_file_modified = 1;
  xctx->saved_cur_undo_ptr = xctx->cur_undo_ptr;
  set_modify(fast ? 2 : 0);
  Tcl_UnsetVar(interp, "room_native_error", TCL_GLOBAL_ONLY);
  return 1;
}

/* Save the open ROOM document. A refusal prints its reason and, with a display, also shows it
 * in a dialog the way upstream reports a failed save (without blocking scripts). */
static int room_save(const char *name, int fast)
{
  int ok = room_save_checked(name, fast);
  if(!ok && has_x) {
    Tcl_Obj *message = Tcl_GetVar2Ex(interp, "room_native_error", NULL, TCL_GLOBAL_ONLY), *alert;
    if(!message) message = Tcl_NewStringObj("ROOM save failed", -1);
    alert = Tcl_NewListObj(0, NULL);
    Tcl_IncrRefCount(message); Tcl_IncrRefCount(alert);
    Tcl_ListObjAppendElement(interp, alert, Tcl_NewStringObj("alert_", -1));
    Tcl_ListObjAppendElement(interp, alert, message);
    Tcl_ListObjAppendElement(interp, alert, Tcl_NewStringObj("", -1));
    Tcl_ListObjAppendElement(interp, alert, Tcl_NewIntObj(1)); /* nowait */
    Tcl_EvalObjEx(interp, alert, TCL_EVAL_GLOBAL);
    Tcl_SetObjResult(interp, message);
    Tcl_DecrRefCount(alert); Tcl_DecrRefCount(message);
  }
  return ok;
}

/* save() in ROOM builds: a refused ROOM save keeps the edits, so it returns -1 and callers stop
 * as on Cancel; 0 would make them go on as on "No" and throw the edits away. */
int room_save_current(int fast)
{
  int ok = save_schematic(xctx->sch[xctx->currsch], fast);
  return ok || !(xctx->room_document || is_room_document(xctx->sch[xctx->currsch])) ? ok : -1;
}

/* Disk undo keeps object ids in undo<n>.room_ids next to undo<n>, in staging order. */
typedef int (*room_id_visit)(uint64_t *id, void *user);
static int room_visit_ids(room_id_visit visit, void *user)
{
  int c, i;
  for(c = 0; c < cadlayers; ++c) {
    for(i = 0; i < xctx->lines[c]; ++i) if(!visit(&xctx->line[c][i].room_id, user)) return 0;
    for(i = 0; i < xctx->rects[c]; ++i) if(!visit(&xctx->rect[c][i].room_id, user)) return 0;
    for(i = 0; i < xctx->arcs[c]; ++i) if(!visit(&xctx->arc[c][i].room_id, user)) return 0;
    for(i = 0; i < xctx->polygons[c]; ++i) if(!visit(&xctx->poly[c][i].room_id, user)) return 0;
  }
  for(i = 0; i < xctx->wires; ++i) if(!visit(&xctx->wire[i].room_id, user)) return 0;
  for(i = 0; i < xctx->texts; ++i) if(!visit(&xctx->text[i].room_id, user)) return 0;
  for(i = 0; i < xctx->instances; ++i) if(!visit(&xctx->inst[i].room_id, user)) return 0;
  return 1;
}

static int room_write_id(uint64_t *id, void *fd)
{
  return fprintf((FILE *)fd, "%llu\n", (unsigned long long)*id) > 0;
}

static int room_read_id(uint64_t *id, void *fd)
{
  unsigned long long value;
  if(fscanf((FILE *)fd, "%llu", &value) != 1) return 0;
  *id = value; return 1;
}

static void room_store_undo_ids(int slot)
{
  char name[PATH_MAX]; FILE *fd; int ok;
  my_snprintf(name, S(name), "%s/undo%d.room_ids", xctx->undo_dirname, slot);
  fd = fopen(name, "w"); ok = fd != NULL;
  if(ok) { ok = room_visit_ids(room_write_id, fd) && fprintf(fd, "end\n") > 0; ok = !fclose(fd) && ok; }
  if(!ok) info("ROOM: cannot store object ids for disk undo in %s\n", name);
}

/* The end marker proves the restored drawing has as many objects as were stored. */
static void room_restore_undo_ids(int slot)
{
  char name[PATH_MAX], end[8] = ""; FILE *fd; int ok;
  my_snprintf(name, S(name), "%s/undo%d.room_ids", xctx->undo_dirname, slot);
  fd = fopen(name, "r"); ok = fd != NULL;
  if(ok) { ok = room_visit_ids(room_read_id, fd) && fscanf(fd, "%7s", end) == 1 && !strcmp(end, "end"); fclose(fd); }
  if(!ok) {
    xctx->room_ids_lost = 1;
    info("ROOM: object ids could not be restored from %s; saving is refused until reload\n", name);
  }
}

/* Cut and paste keeps object ids within one document session. Copying to the clipboard also
 * writes <clipboard>.room_ids: the session, the clipboard's size and mtime, and one id per record
 * in clipboard order. Pasting it into the same session reuses each id no object in the drawing
 * holds (the object was cut); every other pasted object gets a new editor-local id. */
static uint64_t *room_paste_ids;
static size_t room_paste_count, room_paste_next;

static int room_clipboard_selected(int i)
{
  switch(xctx->sel_array[i].type) {
  case xTEXT: case ARC: case xRECT: case POLYGON: case WIRE: case LINE: case ELEMENT: return 1;
  default: return 0;
  }
}

static uint64_t room_selected_id(int i)
{
  int c = xctx->sel_array[i].col, n = xctx->sel_array[i].n;
  switch(xctx->sel_array[i].type) {
  case xTEXT: return xctx->text[n].room_id;
  case ARC: return xctx->arc[c][n].room_id;
  case xRECT: return xctx->rect[c][n].room_id;
  case POLYGON: return xctx->poly[c][n].room_id;
  case WIRE: return xctx->wire[n].room_id;
  case LINE: return xctx->line[c][n].room_id;
  default: return xctx->inst[n].room_id;
  }
}

static void room_store_clipboard_ids(void)
{
  char name[PATH_MAX]; FILE *fd; struct stat st; int i, ok;
  my_snprintf(name, S(name), "%s.room_ids", clip_file);
  if(!xctx->room_document) { if(!access(name, F_OK)) xunlink(name); return; }
  fd = fopen(name, "w"); ok = fd && !stat(clip_file, &st);
  if(ok) ok = fprintf(fd, "%ld %lu %lld %lld\n", (long)getpid(), xctx->room_session,
                      (long long)st.st_size, (long long)st.st_mtime) > 0;
  for(i = 0; ok && i < xctx->lastsel; ++i)
    if(room_clipboard_selected(i)) ok = fprintf(fd, "%llu\n", (unsigned long long)room_selected_id(i)) > 0;
  if(fd) ok = !fclose(fd) && ok;
  if(!ok) {
    xctx->room_ids_lost = 1;
    info("ROOM: cannot store clipboard object ids in %s; saving is refused until reload\n", name);
    if(!access(name, F_OK)) xunlink(name);
  }
}

static int room_id_in_use(uint64_t *id, void *wanted)
{
  return *id != *(uint64_t *)wanted;
}

void room_begin_paste(void)
{
  char name[PATH_MAX]; FILE *fd; struct stat st; long pid; unsigned long session;
  long long size, mtime; unsigned long long id;
  room_end_paste();
  if(!xctx->room_document) return;
  my_snprintf(name, S(name), "%s.room_ids", clip_file);
  if(!(fd = fopen(name, "r"))) return;
  if(fscanf(fd, "%ld %lu %lld %lld", &pid, &session, &size, &mtime) == 4 && pid == (long)getpid() &&
     session == xctx->room_session && !stat(clip_file, &st) && st.st_size == size && st.st_mtime == mtime) {
    while(fscanf(fd, "%llu", &id) == 1) {
      my_realloc(_ALLOC_ID_, &room_paste_ids, (room_paste_count + 1) * sizeof(uint64_t));
      room_paste_ids[room_paste_count++] = id;
    }
  }
  fclose(fd);
}

uint64_t room_pasted_id(void)
{
  uint64_t id;
  if(room_paste_next >= room_paste_count) return room_new_id();
  id = room_paste_ids[room_paste_next++];
  return room_visit_ids(room_id_in_use, &id) ? id : room_new_id();
}

/* Every clipboard record must have consumed its id; otherwise ids could sit on the wrong objects. */
void room_end_paste(void)
{
  if(room_paste_next != room_paste_count) {
    xctx->room_ids_lost = 1;
    info("ROOM: pasted objects do not match the clipboard ids; saving is refused until reload\n");
  }
  my_free(_ALLOC_ID_, &room_paste_ids);
  room_paste_count = room_paste_next = 0;
}
