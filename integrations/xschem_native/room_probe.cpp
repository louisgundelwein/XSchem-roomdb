// Test helper for structural.py and nets.py.
//   room_probe make <in.sch> <out.room>  convert with ids, reading symbols from XSCHEM_LIBRARY_PATH like
//                                        xschem_to_room, then add a layout view and another cell
//   room_probe regions <file.room>       SHA-256 of every raw cell content except schematic
//                                        views, and every schematic object id
//   room_probe nets <file.room>          every schematic net: id, name, type, term points
//   room_probe objects <file.room>       every schematic shape and instance: id, geometry, properties
//   room_probe settype <file.room> <net> <type>          set a net's signal type, as another tool
//   room_probe addnet <file.room> <name> <type> <x,y>... add a net without wires, as another tool
//   room_probe setshape <file.room> <property> <value>   set that property on every schematic shape
//                                                        holding it, as another tool
#include "database.h"
#include "serialization.h"
#include "room_file_io.h"
#include "xschem_importer.h"
#include "xschem_symbols.h"
#include "object_ids.h"
#include <capnp/serialize.h>
#include <openssl/sha.h>
#include <cstdlib>
#include <fstream>
#include <iomanip>
#include <iostream>
#include <set>
#include <sstream>

namespace {
std::string hex(const kj::Array<capnp::word> &words)
{
    unsigned char digest[SHA256_DIGEST_LENGTH];
    SHA256(reinterpret_cast<const unsigned char *>(words.begin()), words.size() * sizeof(capnp::word), digest);
    std::ostringstream out;
    for (auto c : digest) out << std::hex << std::setw(2) << std::setfill('0') << int(c);
    return out.str();
}

int make(const std::string &input, const std::string &output)
{
    const char *library = std::getenv("XSCHEM_LIBRARY_PATH");
    if (!library || !*library) { std::cerr << "room_probe make needs XSCHEM_LIBRARY_PATH\n"; return 1; }
    room::XschemImporter::Options options;
    options.libraryPath = room::xschem::XschemSymbols::splitLibraryPath(library);
    room::XschemImporter importer(options);
    auto db = importer.importFile(input);
    if (!importer.errors().empty()) { std::cerr << importer.errors().front() << '\n'; return 1; }
    auto &cell = db.lib().cells().at(0);
    room::assignMissingObjectIds(cell.findContent(room::ViewType::Schematic)->block());
    auto &layout = cell.getOrCreateContent(room::ViewType::Layout);
    room::Shape::RectData rect; rect.box = {0, 0, 4000, 2000}; rect.layerId = 0;
    layout.block().shapes().emplace_back(rect);
    room::Shape::PolygonData polygon; polygon.points = {{0, 0}, {1000, 0}, {1000, 3000}}; polygon.layerId = 1;
    layout.block().shapes().emplace_back(polygon);
    room::Instance via("via1", {500, 500});
    layout.block().instances().push_back(via);
    db.lib().getOrCreateCell("via1").properties().push_back({"owner", "layout tool"});
    db.saveToFile(output, room::ViewType::Schematic);
    return 0;
}

int regions(const std::string &path)
{
    const auto data = room::readRoomFileBytes(path);
    kj::ArrayInputStream input(kj::arrayPtr(reinterpret_cast<const kj::byte *>(data.data()), data.size()));
    capnp::InputStreamMessageReader reader(input);
    auto root = reader.getRoot<room::schema::Database>();
    auto cells = root.getLib().getCells();
    for (unsigned c = 0; c < cells.size(); ++c) {
        auto contents = cells[c].getContents();
        bool schematic = false;
        for (auto content : contents) schematic |= content.getPayload().isSchematic();
        std::cout << "cell " << cells[c].getName().cStr();
        if (!schematic) std::cout << " " << hex(capnp::canonicalize(cells[c]));
        std::cout << '\n';
        for (unsigned v = 0; v < contents.size(); ++v) {
            if (contents[v].getPayload().isSchematic()) continue;
            std::cout << "  content " << v << " " << hex(capnp::canonicalize(contents[v])) << '\n';
        }
    }
    const auto db = room::readDatabase(root);
    for (const auto &cell : db.lib().cells()) {
        const auto *view = cell.findContent(room::ViewType::Schematic);
        if (!view) continue;
        for (const auto &s : view->block().shapes()) std::cout << "  shape " << s.id() << '\n';
        for (const auto &i : view->block().instances()) {
            std::string name;
            for (const auto &p : i.properties()) if (p.name == "name") name = p.value;
            std::cout << "  instance " << i.id() << " " << name << " " << i.cellName() << '\n';
        }
        for (const auto &n : view->block().nets()) std::cout << "  net " << n.id() << " " << n.name() << '\n';
    }
    return 0;
}
// The single schematic view of a file written by make; edits are saved with the same storage.
template<class F> int editNets(const std::string &path, F &&edit)
{
    auto db = room::Database::loadFromFile(path);
    for (auto &cell : db.lib().cells()) if (auto *view = cell.findContent(room::ViewType::Schematic)) {
        edit(view->block());
        room::assignMissingObjectIds(view->block());
    }
    db.saveToFile(path, room::ViewType::Schematic);
    return 0;
}

room::SigType sigType(const std::string &name)
{
    for (auto type : {room::SigType::Signal, room::SigType::Power, room::SigType::Ground, room::SigType::Clock})
        if (room::sigTypeToString(type) == name) return type;
    throw std::runtime_error("Unknown signal type " + name);
}

int nets(const std::string &path)
{
    const auto db = room::Database::loadFromFile(path);
    for (const auto &cell : db.lib().cells()) if (const auto *view = cell.findContent(room::ViewType::Schematic))
        for (const auto &n : view->block().nets()) {
            std::set<std::pair<int64_t, int64_t>> points;
            for (const auto &t : n.terms()) {
                if (!points.insert({t.position().x / 1000, t.position().y / 1000}).second)
                    throw std::runtime_error("Duplicate ROOM terminal point in net " + n.name());
            }
            std::cout << "net " << n.id() << " " << n.name() << " " << room::sigTypeToString(n.sigType());
            for (const auto &[x, y] : points) std::cout << " " << x << "," << y;
            std::cout << '\n';
        }
    return 0;
}
std::string properties(const std::vector<room::Property> &list)
{
    std::string out;
    for (const auto &p : list) out += " {" + p.name + "=" + p.value + "}";
    return out;
}

// JSON strings preserve record boundaries and every property byte, including control characters.
std::string jsonString(const std::string &value)
{
    std::ostringstream out;
    out << '"';
    for (unsigned char c : value) {
        if (c == '"' || c == '\\') out << '\\' << c;
        else if (c < 0x20) out << "\\u00" << std::hex << std::setw(2) << std::setfill('0') << int(c);
        else out << c;
    }
    out << '"';
    return out.str();
}

// One line per schematic shape or instance, so tests can compare objects by id.
int objects(const std::string &path)
{
    const auto db = room::Database::loadFromFile(path);
    for (const auto &cell : db.lib().cells()) if (const auto *view = cell.findContent(room::ViewType::Schematic)) {
        for (const auto &s : view->block().shapes()) {
            std::ostringstream out;
            out << "shape " << s.id();
            std::vector<room::Point> points;
            if (const auto *r = s.rect()) points = {{r->box.llx, r->box.lly}, {r->box.urx, r->box.ury}};
            else if (const auto *g = s.polygon()) points = g->points;
            else if (const auto *g = s.path()) points = g->points;
            else if (const auto *t = s.text()) points = {t->position};
            else if (const auto *a = s.arc()) points = {a->center};
            for (const auto &q : points) out << " " << q.x << "," << q.y;
            out << properties(s.properties());
            std::cout << "{\"record\":" << jsonString(out.str()) << "}\n";
        }
        for (const auto &i : view->block().instances()) {
            std::ostringstream out;
            out << "instance " << i.id() << " " << i.cellName() << " " << i.transform().x << "," << i.transform().y
                      << " " << int(i.transform().orient) << properties(i.properties());
            // The Xschem symbol path: editor.xschem.symbol when a converter stored the cell under
            // another name, otherwise the cell name itself.
            std::string symbol = i.cellName();
            for (const auto &p : i.properties())
                if (p.name == "editor.xschem.symbol") symbol = p.value;
            std::cout << "{\"record\":" << jsonString(out.str())
                      << ",\"symbol\":" << jsonString(symbol) << "}\n";
        }
    }
    return 0;
}
} // namespace

int main(int argc, char **argv)
{
    try {
        const std::string mode = argc > 1 ? argv[1] : "";
        if (mode == "make" && argc == 4) return make(argv[2], argv[3]);
        if (mode == "regions" && argc == 3) return regions(argv[2]);
        if (mode == "nets" && argc == 3) return nets(argv[2]);
        if (mode == "objects" && argc == 3) return objects(argv[2]);
        if (mode == "settype" && argc == 5) return editNets(argv[2], [&](room::Block &block) {
            for (auto &n : block.nets()) if (n.name() == argv[3]) { n.setSigType(sigType(argv[4])); return; }
            throw std::runtime_error(std::string("No net ") + argv[3]);
        });
        if (mode == "addnet" && argc >= 6) return editNets(argv[2], [&](room::Block &block) {
            room::Net net(argv[3], sigType(argv[4]));
            for (int i = 5; i < argc; ++i) {
                const std::string point = argv[i];
                const auto comma = point.find(',');
                net.terms().emplace_back(argv[3], 0, room::Point{std::stoll(point.substr(0, comma)) * 1000, std::stoll(point.substr(comma + 1)) * 1000});
            }
            block.nets().push_back(net);
        });
        if (mode == "addterm" && argc == 5) return editNets(argv[2], [&](room::Block &block) {
            const std::string point = argv[4];
            const auto comma = point.find(',');
            for (auto &n : block.nets()) if (n.name() == argv[3]) {
                n.terms().emplace_back(argv[3], 0, room::Point{std::stoll(point.substr(0, comma)) * 1000, std::stoll(point.substr(comma + 1)) * 1000});
                return;
            }
            throw std::runtime_error(std::string("No net ") + argv[3]);
        });
        if (mode == "renamenet" && argc == 5) return editNets(argv[2], [&](room::Block &block) {
            const std::string point = argv[3];
            const auto comma = point.find(',');
            const room::Point at{std::stoll(point.substr(0, comma)) * 1000, std::stoll(point.substr(comma + 1)) * 1000};
            for (auto &n : block.nets()) for (auto &t : n.terms()) if (t.position().x == at.x && t.position().y == at.y) {
                n.setName(argv[4]);
                std::vector<room::Term> terms;
                for (const auto &u : n.terms()) terms.emplace_back(argv[4], 0, u.position());
                n.terms() = terms;
                return;
            }
            throw std::runtime_error(std::string("No net at ") + argv[3]);
        });
        if (mode == "setproperty" && argc == 6) return editNets(argv[2], [&](room::Block &block) {
            for (auto &i : block.instances()) {
                bool named = false;
                for (const auto &p : i.properties()) if (p.name == "name" && p.value == argv[3]) named = true;
                if (named) { i.properties().push_back({argv[4], argv[5]}); return; }
            }
            throw std::runtime_error("Instance not found");
        });
        if (mode == "setshape" && argc == 5) return editNets(argv[2], [&](room::Block &block) {
            int set = 0;
            for (auto &shape : block.shapes())
                for (auto &p : shape.properties()) if (p.name == argv[3]) { p.value = argv[4]; ++set; }
            if (!set) throw std::runtime_error(std::string("No shape has ") + argv[3]);
        });
        std::cerr << "usage: room_probe make <in.sch> <out.room> | regions|nets|objects <file.room> | settype <file.room> <net> <type>"
                     " | renamenet <file.room> <x,y> <name> | addnet <file.room> <name> <type> <x,y>... | addterm <file.room> <net> <x,y> | setshape <file.room> <property> <value>\n";
    } catch (const std::exception &e) { std::cerr << e.what() << '\n'; }
    return 2;
}
