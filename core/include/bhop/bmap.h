#pragma once
// On-disk map format. Little-endian, 4-byte aligned plain structs. tools/mapkit/bmap.py writes it.
// Positions are in Source units, Z up, and textures are separate files next to the .bmap, or in a
// folder that several maps share.
//
//   FileHeader | ChunkEntry[chunkCount] | chunk payloads (16-byte aligned)
//
// A chunk is an array of one struct. Readers skip unknown chunk tags.
#include <cstdint>

#include "bhop/math.h"

namespace bhop::bmap {

inline constexpr uint32_t kMagic = 0x50414D42;  // "BMAP"
inline constexpr uint32_t kVersion = 1;

constexpr uint32_t tag(const char (&s)[5]) {
    return uint32_t(uint8_t(s[0])) | uint32_t(uint8_t(s[1])) << 8 | uint32_t(uint8_t(s[2])) << 16 |
           uint32_t(uint8_t(s[3])) << 24;
}

struct FileHeader {
    uint32_t magic, version, chunkCount, reserved;
};
struct ChunkEntry {
    uint32_t tag, count;  // count = number of structs
    uint64_t offset, size;  // bytes from file start
};

// "META", exactly one.
struct Meta {
    char name[64];      // file name stem, e.g. "surf_meridian"
    char title[64];     // shown to the player
    uint32_t preset;    // PresetId in movement.h
    uint32_t stageCount;
    Aabb bounds;        // of all render geometry
};

// ---- Gameplay ----

// "BRSH". Convex solid = intersection of the half-spaces of its planes. Face planes only, the
// loader derives bevels.
struct Brush {
    uint32_t firstPlane, planeCount;  // into "PLAN" (bhop::Plane)
    uint32_t surface;                 // SurfaceKind, selects sounds
    uint32_t flags;                   // reserved, 0
};
enum class SurfaceKind : uint32_t { Stone, Metal, Glass, Wood };

enum class VolumeKind : uint32_t {
    Start,       // timer is armed while inside, starts on leaving
    Finish,      // stops the timer
    Checkpoint,  // sets the current stage to `stage`
    Reset,       // sends the player to the current stage's spawn
    Linger,      // like Reset, but only after standing on ground inside for param.x seconds
    Push,        // sets baseVelocity to `param` while inside, leaving adds the horizontal part to velocity

    // Only in maps from other games.
    Warp,        // moves the player from around `from` of its teleport to the same place around `origin`
    Cancel,      // stops the timer until the next start
    NoJump,      // the jump button does nothing inside
    SpeedLimit,  // on ground inside, horizontal speed is at most param.x
};
// "VOLU". Convex, planes in "PLAN". Triggers when the player's hull overlaps it.
struct Volume {
    uint32_t firstPlane, planeCount;
    uint32_t kind;   // VolumeKind
    uint32_t stage;
    Vec3 param;
    union {
        uint32_t target;    // Reset, Linger: 0 for the current stage's spawn. They and Warp: n for entry n - 1 of "TELE"
        uint32_t reserved;  // its name before there were teleports
    };
};

// "SPWN". One per stage, index = stage.
struct Spawn {
    Vec3 origin;  // feet
    float yaw;
};

enum class VelocityRule : uint32_t {
    Keep,
    Stop,
    KeepFall,  // only what points down
    Redirect,  // the same horizontal speed, towards `yaw`
};
enum TeleportFlags : uint32_t {
    kTeleportTurnsView = 1,  // the player looks towards `yaw` afterwards
};
// "TELE", optional.
struct Teleport {
    Vec3 origin;  // feet
    float yaw;    // for Warp the angle by which place, velocity and view turn
    Vec3 from;    // Warp only
    uint32_t velocity;  // VelocityRule
    uint32_t flags;     // TeleportFlags
    uint32_t reserved[3];
};

// "RULE", optional, at most one.
struct Rules {
    float maxVelocity;  // replaces that of the preset
    uint32_t reserved[3];
};

// ---- Rendering ----

// "VERT"
struct Vertex {
    Vec3 position;
    Vec3 normal;
    float tangent[4];  // xyz, w = bitangent sign. bitangent = cross(normal, tangent) * w
    float uv[2];       // material
    float lightmapUv[2];
};
// "INDX" is uint32_t[]. Counter-clockwise triangles are front-facing.

// "DRAW". A spatially compact part of the world with one material, small enough to cull.
struct Draw {
    uint32_t firstIndex, indexCount;
    uint32_t material;
    uint32_t reserved;
    Aabb bounds;
};

enum MaterialFlags : uint32_t {
    kMaterialWater = 1,  // animated normals, no lightmap
    kMaterialGlass = 2,  // blended after opaque
    kMaterialTwoSided = 4,
    kMaterialCutout = 8,       // nothing is there where the base colour's alpha is below a half
    kMaterialPaint = 16,       // blended after opaque. Alpha is how much of what is behind it hides, and the
                               // emission is added on top. Lit by the lightmap
    kMaterialVertexLight = 32,  // the bits of Vertex::lightmapUv[0] are irradiance / pi in the layout of
                                // Rgb9e5Float, and stand for the lightmap. No normal map
    kMaterialTwoLayers = 64,   // emissiveTexture is a second base colour. |Vertex::tangent[3]| - 1 is its share
    kMaterialPool = 128,       // water that ends with its surface. Without it the sea goes on to the horizon
    kMaterialShadowOnly = 256,  // is in the way of the sun and is not drawn. For walls whose back nobody sees
};
inline constexpr uint32_t kNoTexture = 0xFFFFFFFF;

// "MATL"
//
// Glass: baseColor.rgb tints what is seen through it. baseColor.a is the share of light the pane
// scatters like paint, as frosting or dust does. Clear glass is about 0.02.
//
// Water: baseColor.rgb is the light deep water sends back per unit of light arriving on it. Colours
// it lacks are absorbed first. baseColor.a scales how fast that happens: 1 hides things within a few
// hundred units. normalScale is the height of the waves, 1 for a breezy sea and 0.1 for a still
// pool. Every water surface lies at Environment::waterHeight, and the first water material counts.
struct Material {
    char name[64];
    float baseColor[4];  // linear, multiplies the texture
    float emissive[3];   // linear radiance, same scale as the lightmap
    float roughness;     // multiplies ORM.g
    float metallic;      // multiplies ORM.b
    float normalScale;
    uint32_t baseColorTexture, normalTexture, ormTexture, emissiveTexture;  // into "TEXR"
    uint32_t flags;
    uint32_t reserved;
};

enum class TextureFormat : uint32_t {
    Rgba8Srgb,    // .png
    Rgba8Linear,  // .png, normal maps (OpenGL convention, +Y up) and ORM
    Rgba16Float,  // raw half floats, tightly packed, top row first, layers consecutive

    // Written by render/tools/pack.mm. The files are packed textures, see PackedHeader.
    AstcSrgb,     // ASTC blocks, colour in sRGB
    AstcLinear,   // ASTC blocks, ORM. In a material with a Bc5Normal map, alpha is the slope deviation that
                  // the filtering of the normals lost, as importNormals in load.metal defines it
    Bc5Normal,    // BC5 blocks, normal.xy * 0.5 + 0.5 (+Y up). Only together with an ORM texture
    Bc6hFloat,    // BC6H blocks, unsigned
    Rgb9e5Float,  // one 32-bit word per texel: red in the low 9 bits, green, blue, 5 bits of exponent
};
// "TEXR"
struct Texture {
    // Relative to the .bmap. It may begin with one "../" to reach a folder next to the map's own, and
    // has no other ".." in it.
    char file[96];
    uint32_t width, height, layers;
    uint32_t format;  // TextureFormat
};

// A packed texture file:
//
//   PackedHeader | PackedChunk[chunkCount] | the bytes of the chunks, one after the other
//
// Put together, the unpacked chunks are what the GPU reads: the mips from large to small, the layers
// of a mip one after the other, and in a layer the rows of blocks, top row first, without padding.
//
// Chunks of Rgb9e5Float textures hold prediction errors instead of the words, in four planes with one
// byte per texel. With L, U and C for the texels one to the left (the last of the row above in the first
// column), one up and one up and left, and guess(L, U, C) = min(L, U) if C >= max(L, U), max(L, U) if
// C <= min(L, U), else L + U - C:
//
//   exponent = guess of the neighbours' exponents + low 5 bits of plane 3, modulo 32
//   mantissa = guess of the neighbours' mantissas, shifted to the texel's own exponent and at most 511,
//              + error, modulo 512. The error is folded to 0, -1, 1, -2, 2 ... Its low 8 bits are in
//              planes 0 to 2 for red, green and blue, its highest bit is bit 5, 6 or 7 of plane 3
//
// Each chunk starts anew: what lies before it counts as 0 for L, as L for U and as U for C.
struct PackedHeader {
    uint32_t magic;  // kPackedMagic
    uint32_t format, width, height, layers;  // as in the map's Texture
    uint32_t levels;      // number of mips
    uint32_t blockSize;   // texels along the side of a block. 4, 5, 6 or 8 for ASTC, 4 for BC, else 1
    uint32_t chunkCount;
    uint32_t checksum;    // CRC-32 of this header, with 0 in this field, and the PackedChunks after it
};
struct PackedChunk {
    uint32_t size;      // in the file. Equal to the unpacked size: stored as it is. Less: LZFSE
    uint32_t checksum;  // CRC-32 of these bytes
};
inline constexpr uint32_t kPackedMagic = 0x58455442;           // "BTEX"
inline constexpr uint32_t kPackedChunkSize = uint32_t(1) << 20;  // unpacked bytes of every chunk but the last

// "ENVI", exactly one.
//
// The lightmap holds everything except direct sunlight: sky, bounced sun, emissive surfaces.
// It has three layers, one per tangent-space direction kLightmapBasis. Each stores irradiance / pi
// arriving at a surface facing that direction, so a white diffuse surface shows the stored value.
// Direct sun is evaluated at runtime with a shadow map rendered once at load.
//
// The renderer weights layer i by max(0, dot(n, kLightmapBasis[i]))^2 and divides by the sum of the
// weights, so a pixel without normal-map detail shows the plain mean of the three layers. The mean
// of raw irradiances at the tilted directions is 20 to 40% too dark for that pixel, so a baker
// scales the three layers of a texel together until their mean is irradiance / pi at the surface
// normal. Lightmaps are filtered bicubically: charts need 3 texels of dilated padding.
struct Environment {
    Vec3 sunDirection;   // unit, towards the sun
    float sunAngularRadius;  // radians
    float sunRadiance[3];    // irradiance / pi on a surface facing the sun, same scale as lightmap
    float exposure;          // multiplies scene radiance before tone mapping
    float fogColor[3];
    float fogDensity;        // extinction per unit at fogHeight
    float fogHeight;         // z in units
    float fogFalloff;        // density *= exp(-(z - fogHeight) * fogFalloff)
    float waterHeight;       // z of the water surface, -1e9 if none
    uint32_t lightmapTexture;  // Rgba16Float, Bc6hFloat or Rgb9e5Float, 3 layers, or kNoTexture
    uint32_t skyTexture;       // the same formats, equirect. u=0.5 looks along +x, u grows towards
                               // -y, v=0 is straight up. Contains no sun disc.
    float steadiness;          // 0: the exposure opens in dark places, 1: never. For glowing colours on black
    uint32_t reserved[2];
};

// Tangent-space (t, b, n) directions of the lightmap layers. Orthonormal.
inline constexpr float kLightmapBasis[3][3] = {
    {0.81649658f, 0.0f, 0.57735027f},
    {-0.40824829f, 0.70710678f, 0.57735027f},
    {-0.40824829f, -0.70710678f, 0.57735027f},
};

// "NODE" and "SEEN", both or none. What can be seen from where, so that the rest is not drawn.
//
// Start at the first node and go to child[0] if dot(n, eye) >= d, else to child[1], until it is negative.
// -1 means that nothing is known there and everything must be drawn, and -2 - c is cluster c.
struct Node {
    Plane plane;
    int32_t child[2];  // a node's children come after it
};
// "SEEN" is uint32_t[]: for every cluster (draws + 31) / 32 words with a bit for each draw, lowest bit first.

// "PROB". Reflection capture points. The renderer captures them at load.
struct Probe {
    Vec3 position;
    float reserved;
    Aabb influence;  // also the box used for parallax correction
};

static_assert(sizeof(FileHeader) == 16);
static_assert(sizeof(ChunkEntry) == 24);
static_assert(sizeof(Meta) == 160);
static_assert(sizeof(Brush) == 16);
static_assert(sizeof(Plane) == 16);
static_assert(sizeof(Volume) == 32);
static_assert(sizeof(Spawn) == 16);
static_assert(sizeof(Teleport) == 48);
static_assert(sizeof(Rules) == 16);
static_assert(sizeof(Vertex) == 56);
static_assert(sizeof(Draw) == 40);
static_assert(sizeof(Material) == 128);
static_assert(sizeof(Texture) == 112);
static_assert(sizeof(PackedHeader) == 36);
static_assert(sizeof(PackedChunk) == 8);
static_assert(sizeof(Environment) == 80);
static_assert(sizeof(Probe) == 40);
static_assert(sizeof(Node) == 24);

}  // namespace bhop::bmap
