// Stage 1 and 2: read a GGUF model file and turn its tensors into floats.
#pragma once
#include <cstdint>
#include <cstdio>
#include <cstring>
#include <stdexcept>
#include <string>
#include <string_view>
#include <unordered_map>
#include <vector>

#ifdef __F16C__
#include <immintrin.h>
#endif

#ifdef _WIN32
#ifndef NOMINMAX
#define NOMINMAX
#endif
#ifndef WIN32_LEAN_AND_MEAN
#define WIN32_LEAN_AND_MEAN
#endif
#include <windows.h>
#else
#include <fcntl.h>
#include <sys/mman.h>
#include <sys/stat.h>
#include <unistd.h>
#endif

namespace llm {

// ------------------------------------------------------------------ numbers

inline float half_to_float(std::uint16_t h) {
#ifdef __F16C__
    return _cvtsh_ss(h);  // one instruction on processors that have F16C
#else
    std::uint32_t sign = (std::uint32_t)(h & 0x8000) << 16;
    std::uint32_t exp = (h >> 10) & 0x1F;
    std::uint32_t man = h & 0x3FF;
    std::uint32_t bits;
    if (exp == 0) {
        if (man == 0) {
            bits = sign;
        } else {  // subnormal: shift until the leading 1 reaches the hidden bit
            int e = -1;
            do { man <<= 1; ++e; } while (!(man & 0x400));
            bits = sign | ((std::uint32_t)(127 - 15 - e) << 23) | ((man & 0x3FF) << 13);
        }
    } else if (exp == 31) {
        bits = sign | 0x7F800000u | (man << 13);  // infinity or NaN
    } else {
        bits = sign | ((exp - 15 + 127) << 23) | (man << 13);
    }
    float f;
    std::memcpy(&f, &bits, 4);
    return f;
#endif
}

// One block of 32 weights: a half-precision scale and 32 signed bytes. Value i is d * qs[i].
struct BlockQ8_0 {
    std::uint16_t d;
    std::int8_t qs[32];
};
static_assert(sizeof(BlockQ8_0) == 34, "a Q8_0 block is 34 bytes");

// ------------------------------------------------------------------ file

enum : std::uint32_t {
    GGUF_U8, GGUF_I8, GGUF_U16, GGUF_I16, GGUF_U32, GGUF_I32, GGUF_F32, GGUF_BOOL,
    GGUF_STRING, GGUF_ARRAY, GGUF_U64, GGUF_I64, GGUF_F64
};
enum : std::uint32_t { GGML_F32 = 0, GGML_F16 = 1, GGML_Q8_0 = 8 };

inline const char* gguf_type_name(std::uint32_t t) {
    static const char* names[] = {"u8", "i8", "u16", "i16", "u32", "i32", "f32", "bool",
                                  "string", "array", "u64", "i64", "f64"};
    return t < 13 ? names[t] : "?";
}
inline const char* ggml_type_name(std::uint32_t t) {
    return t == GGML_F32 ? "f32" : t == GGML_F16 ? "f16" : t == GGML_Q8_0 ? "q8_0" : "?";
}

// A whole file mapped into memory, read-only.
class MappedFile {
public:
    explicit MappedFile(const std::string& path) {
#ifdef _WIN32
        file_ = CreateFileA(path.c_str(), GENERIC_READ, FILE_SHARE_READ, nullptr, OPEN_EXISTING,
                            FILE_ATTRIBUTE_NORMAL, nullptr);
        if (file_ == INVALID_HANDLE_VALUE) throw std::runtime_error("cannot open " + path);
        LARGE_INTEGER size;
        GetFileSizeEx(file_, &size);
        size_ = (std::size_t)size.QuadPart;
        if (size_ == 0) { data_ = nullptr; return; }
        map_ = CreateFileMappingA(file_, nullptr, PAGE_READONLY, 0, 0, nullptr);
        if (!map_) throw std::runtime_error("cannot map " + path);
        data_ = (const std::uint8_t*)MapViewOfFile(map_, FILE_MAP_READ, 0, 0, 0);
        if (!data_) throw std::runtime_error("cannot map " + path);
#else
        fd_ = open(path.c_str(), O_RDONLY);
        if (fd_ < 0) throw std::runtime_error("cannot open " + path);
        struct stat st;
        fstat(fd_, &st);
        size_ = (std::size_t)st.st_size;
        if (size_ == 0) { data_ = nullptr; return; }
        void* p = mmap(nullptr, size_, PROT_READ, MAP_SHARED, fd_, 0);
        if (p == MAP_FAILED) throw std::runtime_error("cannot map " + path);
        data_ = (const std::uint8_t*)p;
#endif
    }
    ~MappedFile() {
#ifdef _WIN32
        if (data_) UnmapViewOfFile(data_);
        if (map_) CloseHandle(map_);
        if (file_ != INVALID_HANDLE_VALUE) CloseHandle(file_);
#else
        if (data_) munmap((void*)data_, size_);
        if (fd_ >= 0) close(fd_);
#endif
    }
    MappedFile(const MappedFile&) = delete;
    MappedFile& operator=(const MappedFile&) = delete;
    const std::uint8_t* data() const { return data_; }
    std::size_t size() const { return size_; }

private:
    const std::uint8_t* data_ = nullptr;
    std::size_t size_ = 0;
#ifdef _WIN32
    HANDLE file_ = INVALID_HANDLE_VALUE;
    HANDLE map_ = nullptr;
#else
    int fd_ = -1;
#endif
};

// One key-value pair. Scalars keep their value in `i` (integers, bool), `u` or `f`; strings in `s`;
// arrays keep their element type and length, and string and integer arrays also keep their items.
struct KeyValue {
    std::string key;
    std::uint32_t type = 0;
    std::int64_t i = 0;
    std::uint64_t u = 0;
    double f = 0;
    std::string s;
    std::uint32_t elem_type = 0;
    std::uint64_t length = 0;
    std::vector<std::string> strings;
    std::vector<std::int64_t> ints;
};

struct TensorInfo {
    std::string name;
    std::vector<std::uint64_t> dims;
    std::uint32_t type = 0;
    std::uint64_t offset = 0;  // from the start of the file
    const std::uint8_t* data = nullptr;
    std::uint64_t elements() const {
        std::uint64_t n = 1;
        for (auto d : dims) n *= d;  // parse() has checked that this cannot overflow
        return n;
    }
    std::uint64_t row_length() const { return dims.empty() ? 1 : dims[0]; }
    std::uint64_t rows() const { return dims.empty() || dims[0] == 0 ? 0 : elements() / dims[0]; }
};

inline std::size_t row_bytes(std::uint32_t type, std::uint64_t n);
inline bool known_type(std::uint32_t type) { return type == GGML_F32 || type == GGML_F16 || type == GGML_Q8_0; }

class Gguf {
public:
    explicit Gguf(const std::string& path) : file_(path) { parse(); }

    std::uint32_t version = 0;
    std::vector<KeyValue> kvs;
    std::vector<TensorInfo> tensors;

    const KeyValue* find(std::string_view key) const {
        for (const auto& kv : kvs)
            if (kv.key == key) return &kv;
        return nullptr;
    }
    const KeyValue& need(std::string_view key) const {
        const KeyValue* kv = find(key);
        if (!kv) throw std::runtime_error("the model has no key " + std::string(key));
        return *kv;
    }
    std::uint64_t get_uint(std::string_view key) const {
        const KeyValue& kv = need(key);
        return kv.type == GGUF_U64 || kv.type == GGUF_U32 || kv.type == GGUF_U16 || kv.type == GGUF_U8
                   ? kv.u : (std::uint64_t)kv.i;
    }
    double get_float(std::string_view key) const { return need(key).f; }
    const TensorInfo* tensor(std::string_view name) const {
        auto it = by_name_.find(std::string(name));
        return it == by_name_.end() ? nullptr : &tensors[it->second];
    }
    const TensorInfo& need_tensor(std::string_view name) const {
        const TensorInfo* t = tensor(name);
        if (!t) throw std::runtime_error("the model has no tensor " + std::string(name));
        return *t;
    }

private:
    MappedFile file_;
    std::size_t pos_ = 0;
    std::unordered_map<std::string, std::size_t> by_name_;

    const std::uint8_t* take(std::size_t n) {
        if (n > file_.size() - pos_) throw std::runtime_error("the file ends too early");  // no overflow in pos_ + n
        const std::uint8_t* p = file_.data() + pos_;
        pos_ += n;
        return p;
    }
    template <class T> T read() {
        T v;
        std::memcpy(&v, take(sizeof(T)), sizeof(T));
        return v;
    }
    std::string read_string() {
        std::uint64_t n = read<std::uint64_t>();
        const std::uint8_t* p = take(n);
        return std::string((const char*)p, n);
    }
    // Reads one value of type t into kv (for scalars and strings).
    void read_scalar(std::uint32_t t, KeyValue& kv) {
        switch (t) {
            case GGUF_U8: kv.u = read<std::uint8_t>(); kv.i = (std::int64_t)kv.u; break;
            case GGUF_I8: kv.i = read<std::int8_t>(); break;
            case GGUF_U16: kv.u = read<std::uint16_t>(); kv.i = (std::int64_t)kv.u; break;
            case GGUF_I16: kv.i = read<std::int16_t>(); break;
            case GGUF_U32: kv.u = read<std::uint32_t>(); kv.i = (std::int64_t)kv.u; break;
            case GGUF_I32: kv.i = read<std::int32_t>(); break;
            case GGUF_F32: kv.f = read<float>(); break;
            case GGUF_BOOL: kv.i = read<std::uint8_t>() != 0; break;
            case GGUF_STRING: kv.s = read_string(); break;
            case GGUF_U64: kv.u = read<std::uint64_t>(); kv.i = (std::int64_t)kv.u; break;
            case GGUF_I64: kv.i = read<std::int64_t>(); break;
            case GGUF_F64: kv.f = read<double>(); break;
            default: throw std::runtime_error("unknown value type " + std::to_string(t));
        }
    }
    void skip_value(std::uint32_t t) {
        if (t == GGUF_ARRAY) {
            std::uint32_t et = read<std::uint32_t>();
            std::uint64_t n = read<std::uint64_t>();
            for (std::uint64_t k = 0; k < n; ++k) skip_value(et);
            return;
        }
        KeyValue tmp;
        read_scalar(t, tmp);
    }
    void parse() {
        if (file_.size() < 4 || std::memcmp(take(4), "GGUF", 4) != 0) throw std::runtime_error("not a GGUF file");
        version = read<std::uint32_t>();
        if (version < 2 || version > 3)
            throw std::runtime_error("GGUF version " + std::to_string(version) + " is not supported (expected 2 or 3)");
        std::uint64_t n_tensors = read<std::uint64_t>();
        std::uint64_t n_kv = read<std::uint64_t>();
        std::uint64_t alignment = 32;
        for (std::uint64_t k = 0; k < n_kv; ++k) {
            KeyValue kv;
            kv.key = read_string();
            kv.type = read<std::uint32_t>();
            if (kv.type == GGUF_ARRAY) {
                kv.elem_type = read<std::uint32_t>();
                kv.length = read<std::uint64_t>();
                for (std::uint64_t e = 0; e < kv.length; ++e) {
                    if (kv.elem_type == GGUF_STRING) {
                        kv.strings.push_back(read_string());
                    } else if (kv.elem_type == GGUF_ARRAY) {
                        skip_value(GGUF_ARRAY);
                    } else {
                        KeyValue item;
                        read_scalar(kv.elem_type, item);
                        if (kv.elem_type != GGUF_F32 && kv.elem_type != GGUF_F64)
                            kv.ints.push_back(item.i);  // integer and bool arrays keep their items
                    }
                }
            } else {
                read_scalar(kv.type, kv);
            }
            if (kv.key == "general.alignment" && kv.type == GGUF_U32) alignment = kv.u;
            if (kv.key == "general.alignment" && (kv.type != GGUF_U32 || kv.u == 0 || (kv.u & (kv.u - 1)) != 0))
                throw std::runtime_error("general.alignment must be a u32 power of two");
            kvs.push_back(std::move(kv));
        }
        for (std::uint64_t k = 0; k < n_tensors; ++k) {
            TensorInfo t;
            t.name = read_string();
            std::uint32_t nd = read<std::uint32_t>();
            if (nd > 4) throw std::runtime_error(t.name + " has " + std::to_string(nd) + " dimensions (at most 4)");
            std::uint64_t count = 1;
            for (std::uint32_t d = 0; d < nd; ++d) {
                std::uint64_t n = read<std::uint64_t>();
                if (n != 0 && count > UINT64_MAX / n) throw std::runtime_error(t.name + ": too many elements");
                count *= n;
                t.dims.push_back(n);
            }
            t.type = read<std::uint32_t>();
            t.offset = read<std::uint64_t>();
            tensors.push_back(std::move(t));
        }
        std::uint64_t start = (pos_ + alignment - 1) / alignment * alignment;
        for (std::size_t k = 0; k < tensors.size(); ++k) {
            TensorInfo& t = tensors[k];
            if (t.offset % alignment != 0) throw std::runtime_error(t.name + ": data offset is not aligned");
            t.offset += start;
            if (t.offset > file_.size()) throw std::runtime_error(t.name + " lies past the end of the file");
            if (known_type(t.type)) {  // other types are listed by `info` but cannot be read
                if (t.type == GGML_Q8_0 && t.row_length() % 32 != 0)
                    throw std::runtime_error(t.name + ": a q8_0 row must be a multiple of 32 long");
                std::uint64_t bytes = row_bytes(t.type, t.row_length()) * t.rows();
                if (bytes > file_.size() - t.offset)
                    throw std::runtime_error(t.name + " lies past the end of the file (an unfinished download?)");
            }
            t.data = file_.data() + t.offset;
            if (!by_name_.emplace(t.name, k).second) throw std::runtime_error("two tensors are named " + t.name);
        }
    }
};

// Bytes in one row of a tensor of this type.
inline std::size_t row_bytes(std::uint32_t type, std::uint64_t n) {
    switch (type) {
        case GGML_F32: return n * 4;
        case GGML_F16: return n * 2;
        case GGML_Q8_0: return n / 32 * sizeof(BlockQ8_0);
    }
    throw std::runtime_error(std::string("tensor type not supported: ") + std::to_string(type));
}

// Writes the n floats of row `row` of tensor t into out.
inline void dequantize_row(const TensorInfo& t, std::uint64_t row, float* out) {
    std::uint64_t n = t.row_length();
    const std::uint8_t* p = t.data + row * row_bytes(t.type, n);
    if (t.type == GGML_F32) {
        std::memcpy(out, p, n * 4);
    } else if (t.type == GGML_F16) {
        for (std::uint64_t k = 0; k < n; ++k) {
            std::uint16_t h;
            std::memcpy(&h, p + 2 * k, 2);
            out[k] = half_to_float(h);
        }
    } else if (t.type == GGML_Q8_0) {
        const BlockQ8_0* b = (const BlockQ8_0*)p;
        for (std::uint64_t blk = 0; blk < n / 32; ++blk) {
            float d;
            { std::uint32_t u = (std::uint32_t)b[blk].d << 16; std::memcpy(&d, &u, 4); }
            for (int k = 0; k < 32; ++k) out[blk * 32 + k] = d * b[blk].qs[k];
        }
    } else {
        throw std::runtime_error("tensor type not supported");
    }
}

// The text of a string value with \, newline, carriage return and tab escaped, so it fits on one line.
inline std::string escape(const std::string& s) {
    std::string out;
    for (char c : s) {
        if (c == '\\') out += "\\\\";
        else if (c == '\n') out += "\\n";
        else if (c == '\r') out += "\\r";
        else if (c == '\t') out += "\\t";
        else out += c;
    }
    return out;
}

}  // namespace llm
