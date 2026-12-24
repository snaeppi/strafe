#include "pack.h"

#include <CommonCrypto/CommonDigest.h>
#include <copyfile.h>
#include <fcntl.h>
#include <sys/file.h>
#include <unistd.h>

#include <cstring>
#include <fstream>
#include <iterator>
#include <set>

#include "map_file.h"
#include "texture_encoder.h"

namespace bhop {
namespace {

namespace fs = std::filesystem;
using bmap::TextureFormat;

// Part of every cached file's name. Change it when the encoder gives different results.
constexpr char kRecipe[] = "5";

constexpr char kMapFile[] = "map.bmap", kThumbnail[] = "thumbnail.png", kExtension[] = ".tex";

// Only one packer at a time may change a folder of maps.
class FolderLock {
public:
    explicit FolderLock(const fs::path& folder) : descriptor_(open(folder.c_str(), O_RDONLY | O_CLOEXEC)) { flock(descriptor_, LOCK_EX); }
    FolderLock(const FolderLock&) = delete;
    ~FolderLock() { close(descriptor_); }

private:
    int descriptor_;
};

std::vector<char> readFile(const fs::path& path) {
    std::ifstream file(path, std::ios::binary);
    return {std::istreambuf_iterator<char>(file), {}};
}

std::string digest(const std::vector<fs::path>& paths, TextureFormat format, std::string& error) {
    CC_SHA256_CTX context;
    CC_SHA256_Init(&context);
    CC_SHA256_Update(&context, kRecipe, sizeof(kRecipe));
    CC_SHA256_Update(&context, &format, sizeof(format));
    std::vector<char> buffer(1 << 20);
    for (const fs::path& path : paths) {
        std::ifstream file(path, std::ios::binary);
        while (file) {
            file.read(buffer.data(), std::streamsize(buffer.size()));
            CC_SHA256_Update(&context, buffer.data(), CC_LONG(file.gcount()));
        }
        if (!file.eof()) return error = "cannot read " + path.string(), "";
    }
    unsigned char hash[CC_SHA256_DIGEST_LENGTH];
    CC_SHA256_Final(hash, &context);
    std::string text;
    for (int i = 0; i < 8; ++i) {
        char hex[3];
        std::snprintf(hex, sizeof(hex), "%02x", hash[i]);
        text += hex;
    }
    return text;
}

// The textures of the packed map, and which of them replaces which use of the old ones.
class TextureList {
public:
    TextureList(id<MTLDevice> device, const MapFile& map, const fs::path& shared, const fs::path& cache)
        : device_(device), map_(map), shared_(shared), cache_(cache) {}

    // Turns an index into the old list into one into the new list.
    bool replace(uint32_t& index, const TextureSource& source, std::string& error) {
        if (source.index == bmap::kNoTexture && source.normals == bmap::kNoTexture) return true;
        const auto known = std::find(uses_.begin(), uses_.end(), source);
        index = uint32_t(known - uses_.begin());
        if (known != uses_.end()) return true;
        bmap::Texture packed = map_.textures[source.index == bmap::kNoTexture ? source.normals : source.index];
        packed.format = uint32_t(source.format);
        if (!provide(source, packed, error)) return false;
        uses_.push_back(source);
        textures.push_back(packed);
        return true;
    }

    std::vector<bmap::Texture> textures;

private:
    bool provide(const TextureSource& source, bmap::Texture& packed, std::string& error) {
        std::vector<fs::path> files;
        for (const uint32_t index : {source.index, source.normals}) if (index != bmap::kNoTexture) files.push_back(map_.texturePath(index));
        const std::string hash = digest(files, source.format, error);
        if (hash.empty()) return false;
        const std::string name = files[0].stem().string().substr(0, 48) + "-" + hash + kExtension;
        const std::string file = "../" + shared_.filename().string() + "/" + name;
        std::memset(packed.file, 0, sizeof(packed.file));
        if (file.size() >= sizeof(packed.file)) return error = "the name of " + files[0].string() + " is too long", false;
        std::memcpy(packed.file, file.data(), file.size());

        std::string missing;
        if (!openPackedTexture(cache_ / name, packed, missing)) {
            std::printf("encoding %s\n", files[0].filename().c_str());
            std::fflush(stdout);
            if (!encoder_ && !(encoder_ = TextureEncoder::create(device_, error))) return false;
            if (!encoder_->encode(map_, source, cache_ / name, error)) return false;
        }
        if (openPackedTexture(shared_ / name, packed, missing)) return true;
        return copy(cache_ / name, shared_ / name, error);
    }

    // Takes no space where the file system can share it.
    static bool copy(const fs::path& from, const fs::path& to, std::string& error) {
        if (copyfile(from.c_str(), to.c_str(), nullptr, COPYFILE_CLONE) == 0) return true;
        return error = "cannot write " + to.string(), false;
    }

    id<MTLDevice> device_;
    const MapFile& map_;
    fs::path shared_, cache_;
    std::unique_ptr<TextureEncoder> encoder_;
    std::vector<TextureSource> uses_;  // parallel to `textures`
};

// The map file with some chunks replaced. Chunks the renderer knows nothing about stay as they are.
std::vector<char> withChunks(const std::vector<char>& old, const std::vector<std::pair<uint32_t, std::span<const std::byte>>>& chunks) {
    bmap::FileHeader header;
    std::memcpy(&header, old.data(), sizeof(header));
    std::vector<bmap::ChunkEntry> entries(header.chunkCount);
    std::memcpy(entries.data(), old.data() + sizeof(header), entries.size() * sizeof(entries[0]));
    std::vector<char> result(sizeof(header) + entries.size() * sizeof(entries[0]));
    for (bmap::ChunkEntry& entry : entries) {
        std::span<const std::byte> bytes = std::as_bytes(std::span(old).subspan(size_t(entry.offset), size_t(entry.size)));
        for (const auto& [tag, replacement] : chunks) {
            if (tag != entry.tag) continue;
            entry.count = uint32_t(replacement.size() / (entry.size / entry.count));
            bytes = replacement;
        }
        result.resize((result.size() + 15) & ~size_t(15));
        entry.offset = result.size();
        entry.size = bytes.size();
        const auto* const first = reinterpret_cast<const char*>(bytes.data());
        result.insert(result.end(), first, first + bytes.size());
    }
    std::memcpy(result.data(), &header, sizeof(header));
    std::memcpy(result.data() + sizeof(header), entries.data(), entries.size() * sizeof(entries[0]));
    return result;
}

// Leaves files alone that are right already, so that their dates tell when the map changed.
bool writeChanges(const fs::path& path, const std::vector<char>& bytes, std::string& error) {
    std::error_code code;
    if (fs::file_size(path, code) == bytes.size() && !code && readFile(path) == bytes) return true;
    std::ofstream file(path, std::ios::binary | std::ios::trunc);
    file.write(bytes.data(), std::streamsize(bytes.size()));
    file.close();
    if (!file) error = "cannot write " + path.string();
    return bool(file);
}

// Everything in the map's folder but the textures and what it was made from: the recorded run, the thumbnail and so on.
bool copyRest(const MapFile& map, const fs::path& target, std::string& error) {
    std::set<fs::path> kept = {kMapFile, kThumbnail};
    std::set<fs::path> textures;
    for (const bmap::Texture& texture : map.textures) textures.insert(texture.file);
    for (const fs::directory_entry& entry : fs::directory_iterator(map.folder)) {
        const fs::path name = entry.path().filename();
        const bool source = name.string().find(".blend") != std::string::npos;
        if (!entry.is_regular_file() || name == kMapFile || textures.contains(name) || source) continue;
        if (!writeChanges(target / name, readFile(entry.path()), error)) return false;
        kept.insert(name);
    }
    for (const fs::directory_entry& entry : fs::directory_iterator(target)) {
        if (entry.is_regular_file() && !kept.contains(entry.path().filename())) fs::remove(entry.path());
    }
    return true;
}

// A map that cannot be read may still need its textures, so then nothing is deleted.
void deleteUnused(const fs::path& maps, const fs::path& shared) {
    std::set<fs::path> used;
    for (const fs::directory_entry& entry : fs::directory_iterator(maps)) {
        const fs::path file = entry.path() / kMapFile;
        if (!fs::exists(file)) continue;
        std::string error;
        const std::optional<MapFile> map = readMapFile(file, error);
        if (!map) return;
        for (const bmap::Texture& texture : map->textures) used.insert(fs::path(texture.file).filename());
    }
    for (const fs::directory_entry& entry : fs::directory_iterator(shared)) {
        const fs::path name = entry.path().filename();
        if (name.extension() == kExtension && !used.contains(name)) fs::remove(entry.path());
    }
}

template <typename T>
std::span<const std::byte> bytesOf(const std::vector<T>& values) { return std::as_bytes(std::span(values)); }

bool pack(id<MTLDevice> device, const fs::path& source, const fs::path& target, const fs::path& cache, std::string& error) {
    const std::optional<MapFile> map = readMapFile(source / kMapFile, error);
    if (!map) return false;
    if (std::any_of(map->textures.begin(), map->textures.end(), isPacked)) return error = source.string() + " is packed already", false;
    if (fs::exists(target) && !fs::is_empty(target) && !fs::exists(target / kMapFile)) return error = target.string() + " is not a map's folder", false;

    const fs::path shared = target.parent_path() / "textures";
    for (const fs::path& folder : {target, shared, cache}) fs::create_directories(folder);
    const FolderLock lock(target.parent_path());

    TextureList list(device, *map, shared, cache);
    std::vector<bmap::Material> materials(map->materials.begin(), map->materials.end());
    const auto replaceColor = [&](uint32_t& index) {
        const bool linear = index != bmap::kNoTexture && map->textures[index].format == uint32_t(TextureFormat::Rgba8Linear);
        return list.replace(index, {.index = index, .format = linear ? TextureFormat::AstcLinear : TextureFormat::AstcSrgb}, error);
    };
    for (bmap::Material& material : materials) {
        const bool replaced = replaceColor(material.baseColorTexture) && replaceColor(material.emissiveTexture) &&
                              list.replace(material.ormTexture, {.index = material.ormTexture, .normals = material.normalTexture, .format = TextureFormat::AstcLinear}, error) &&
                              list.replace(material.normalTexture, {.index = material.normalTexture, .format = TextureFormat::Bc5Normal}, error);
        if (!replaced) return false;
    }
    std::vector<bmap::Environment> environment = {map->environment};
    uint32_t &lightmap = environment[0].lightmapTexture, &sky = environment[0].skyTexture;
    if (!list.replace(lightmap, {.index = lightmap, .format = TextureFormat::Rgb9e5Float}, error)) return false;
    if (!list.replace(sky, {.index = sky, .format = TextureFormat::Bc6hFloat}, error)) return false;

    const std::vector<char> packed = withChunks(map->bytes, {{bmap::tag("MATL"), bytesOf(materials)}, {bmap::tag("ENVI"), bytesOf(environment)},
                                                            {bmap::tag("TEXR"), bytesOf(list.textures)}});
    if (!writeChanges(target / kMapFile, packed, error) || !copyRest(*map, target, error)) return false;
    if (!readMapFile(target / kMapFile, error)) return false;
    deleteUnused(target.parent_path(), shared);
    return true;
}

}  // namespace

bool packMap(id<MTLDevice> device, const fs::path& source, const fs::path& target, const fs::path& cache, std::string& error) {
    try {
        return pack(device, source.lexically_normal(), fs::absolute(target).lexically_normal(), cache, error);
    } catch (const fs::filesystem_error& problem) {
        error = problem.what();
        return false;
    }
}

}  // namespace bhop
