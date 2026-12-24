#include "environment.h"

struct GhostVertex {
    packed_float3 position;  // height 1, feet at the origin, facing +x
    packed_float3 normal;
};
struct GhostVarying {
    float4 clip [[position]];
    float3 relative;
    float3 normal;
    float height;
};

vertex GhostVarying ghostVertex(uint vertexId [[vertex_id]], constant Frame& frame [[buffer(kSlotFrame)]],
                                constant GhostUniforms& ghost [[buffer(kSlotPass)]],
                                constant GhostVertex* vertices [[buffer(kSlotExtra)]]) {
    const float2x2 turn = float2x2(ghost.heading, float2(-ghost.heading.y, ghost.heading.x));
    const float3 p = float3(vertices[vertexId].position) * ghost.height;
    const float3 n = vertices[vertexId].normal;
    GhostVarying out;
    out.relative = ghost.originFromEye + float3(turn * p.xy, p.z);
    out.clip = frame.clipFromRelative * float4(out.relative, 1);
    out.normal = float3(turn * n.xy, n.z);
    out.height = vertices[vertexId].position[2];
    return out;
}

fragment half4 ghostFragment(GhostVarying in [[stage_in]], constant Frame& frame [[buffer(kSlotFrame)]],
                             constant Scene& scene [[buffer(kSlotScene)]],
                             constant GhostUniforms& ghost [[buffer(kSlotPass)]]) {
    const float distance = length(in.relative);
    const float3 view = -in.relative / distance;
    const float nDotV = saturate(dot(normalize(in.normal), view));
    const float rim = pow(1 - nDotV, 3.0f);
    const float core = 0.10f + 0.10f * (1 - nDotV);
    // Fades out before the camera enters it, and towards the feet.
    const float presence = ghost.opacity * smoothstep(40.0f, 140.0f, distance) * mix(0.45f, 1.0f, smoothstep(0.0f, 0.5f, in.height));
    // Constant brightness on screen whatever the map's exposure is.
    const float3 color = float3(0.42f, 0.80f, 1.0f) * (0.55f * core + 1.6f * rim) / frame.exposure;
    const Fog fog = heightFog(scene, frame.eye, in.relative);
    const float cover = saturate(core + 0.55f * rim) * presence;
    return half4(half3(color) * half(presence) * fog.transmittance, half(cover));
}
