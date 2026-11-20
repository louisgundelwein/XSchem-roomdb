// Test helper for structural.py.
//   room_probe make <in.sch> <out.room>  convert with ids, then add a layout view and another cell
//   room_probe regions <file.room>       SHA-256 of every raw cell content except schematic
//                                        views, and every schematic object id
#include "database.h"
#include "serialization.h"
#include "xschem_importer.h"
#include "object_ids.h"
#include <capnp/serialize.h>
#include <openssl/sha.h>
#include <fstream>
#include <iomanip>
#include <iostream>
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
    room::XschemImporter importer;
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
    std::ifstream in(path, std::ios::binary);
    std::string data((std::istreambuf_iterator<char>(in)), {});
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
} // namespace

int main(int argc, char **argv)
{
    try {
        const std::string mode = argc > 1 ? argv[1] : "";
        if (mode == "make" && argc == 4) return make(argv[2], argv[3]);
        if (mode == "regions" && argc == 3) return regions(argv[2]);
        std::cerr << "usage: room_probe make <in.sch> <out.room> | regions <file.room>\n";
    } catch (const std::exception &e) { std::cerr << e.what() << '\n'; }
    return 2;
}
