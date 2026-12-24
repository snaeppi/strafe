#pragma once
#include <filesystem>
#include <fstream>
#include <span>
#include <string>
#include <vector>

#include <unistd.h>

namespace test {

// A file in the temporary folder that disappears with this object.
class ScratchFile {
public:
    explicit ScratchFile(const std::string& name)
        : path_((std::filesystem::temp_directory_path() / ("bhop-" + std::to_string(getpid()) + "-" + name)).string()) {}
    ScratchFile(const ScratchFile&) = delete;
    ~ScratchFile() { std::filesystem::remove(path_); }
    const std::string& path() const { return path_; }
    void write(std::span<const char> bytes) const {
        std::ofstream(path_, std::ios::binary | std::ios::trunc).write(bytes.data(), std::streamsize(bytes.size()));
    }

private:
    std::string path_;
};

inline std::vector<char> readBytes(const std::string& path) {
    std::ifstream file(path, std::ios::binary);
    return {std::istreambuf_iterator<char>(file), {}};
}

}  // namespace test
