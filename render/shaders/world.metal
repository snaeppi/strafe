#include "brdf.h"
#include "water.h"

constant bool kCapture [[function_constant(0)]];  // rendering a reflection probe
constant bool kMirror [[function_constant(1)]];   // rendering the scene reflected in the water

constexpr sampler materialSampler(filter::linear, mip_filter::linear, address::repeat, max_anisotropy(16));

struct WorldVarying {
    float4 clip [[position]];
    float3 relative;  // to the eye
    float3 normal;
    float4 tangent;   // or the light in xyz, for kMaterialVertexLight
    float2 uv;
    float2 lightmapUv [[centroid_perspective]];
    float bulge;
    uint draw [[flat]];
};

inline WorldVarying transformVertex(uint vertexId, uint drawId, constant Frame& frame, constant Scene& scene) {
    constant Vertex& v = scene.vertices[vertexId];
    WorldVarying out;
    out.relative = float3(v.position) - frame.eye;
    out.clip = frame.clipFromRelative * float4(out.relative, 1);
    out.normal = decodeNormal(v.normal);
    const uint bits = scene.materials[scene.draws[drawId].material].bits;
    out.tangent = bits & kMaterialVertexLight ? float4(decodeRgb9e5(as_type<uint>(v.lightmapUv.x)), 1)
                  : bits & kMaterialTwoLayers ? decodeLayeredTangent(v.tangent) : decodeTangent(v.tangent);
    out.uv = v.uv;
    out.lightmapUv = v.lightmapUv;
    out.bulge = v.bulge;
    out.draw = drawId;
    return out;
}
vertex WorldVarying worldVertex(uint vertexId [[vertex_id]], uint drawId [[base_instance]],
                                constant Frame& frame [[buffer(kSlotFrame)]],
                                constant Scene& scene [[buffer(kSlotScene)]]) {
    return transformVertex(vertexId, drawId, frame, scene);
}

// The same with everything below the water cut away.
struct MirrorVarying {
    float4 clip [[position]];
    float3 relative;
    float3 normal;
    float4 tangent;
    float2 uv;
    float2 lightmapUv [[centroid_perspective]];
    float bulge;
    uint draw [[flat]];
    float aboveWater [[clip_distance]][1];
};
vertex MirrorVarying mirrorVertex(uint vertexId [[vertex_id]], uint drawId [[base_instance]],
                                  constant Frame& frame [[buffer(kSlotFrame)]],
                                  constant Scene& scene [[buffer(kSlotScene)]]) {
    const WorldVarying v = transformVertex(vertexId, drawId, frame, scene);
    MirrorVarying out = {v.clip, v.relative, v.normal, v.tangent, v.uv, v.lightmapUv, v.bulge, v.draw, {}};
    out.aboveWater[0] = v.relative.z + frame.eye.z - scene.waterHeight;
    return out;
}

struct Facet {
    float3 vertexNormal;
    float3 planeNormal;  // of the triangle, or of the curved surface it stands for
};

inline Facet facetOf(WorldVarying in, bool frontFacing) {
    Facet f;
    f.vertexNormal = normalize(in.normal) * (frontFacing ? 1 : -1);
    const float3 plane = cross(dfdy(in.relative), dfdx(in.relative));
    f.planeNormal = length_squared(plane) > 0 && in.bulge == 0 ? normalize(plane) : f.vertexNormal;
    f.planeNormal *= dot(f.planeNormal, f.vertexNormal) < 0 ? -1 : 1;
    return f;
}

struct Surface {
    half3 baseColor;
    half opacity;
    half3 emissive;
    half occlusion, roughness, metallic;
    float3 normal;         // with normal map
    float3 planeNormal;
    half3 tangentNormal;   // normal in the lightmap's tangent space
    half normalVariance;   // inside the pixel
};

inline Surface evaluateSurface(WorldVarying in, Facet facet, constant Material& material, bool frontFacing) {
    Surface s;
    half4 base = material.baseColorMap.sample(materialSampler, in.uv);
    float side = in.tangent.w;
    if (material.bits & kMaterialTwoLayers) {
        base = mix(base, material.emissiveMap.sample(materialSampler, in.uv), half(saturate(abs(side) - 1)));
        side = sign(side);
    }
    base *= half4(material.baseColor);
    const half4 orm = material.ormMap.sample(materialSampler, in.uv);
    s.baseColor = base.rgb;
    s.opacity = base.a;
    s.emissive = half3(material.emissive);
    if (material.bits & kMaterialHasEmissiveMap) s.emissive *= material.emissiveMap.sample(materialSampler, in.uv).rgb;
    s.occlusion = orm.r;
    s.roughness = saturate(orm.g * half(material.roughness));
    s.metallic = saturate(orm.b * half(material.metallic));

    s.planeNormal = facet.planeNormal;
    s.normalVariance = normalVariance(half3(facet.vertexNormal));
    s.tangentNormal = half3(0, 0, 1);
    s.normal = facet.vertexNormal;
    if (material.bits & kMaterialHasNormalMap) {
        const half3 texel = material.normalMap.sample(materialSampler, in.uv).rgb;
        const half scale = half(material.normalScale);
        half2 xy = (texel.xy * 2 - 1) * scale;
        s.tangentNormal = normalize(half3(xy, sqrt(saturate(1 - dot(xy, xy)))));
        s.normalVariance += square((material.bits & kMaterialDeviationInOrm ? orm.a : texel.z) * scale);
        const float3 tangent = normalize(in.tangent.xyz - facet.vertexNormal * dot(in.tangent.xyz, facet.vertexNormal));
        const float3 bitangent = cross(facet.vertexNormal, tangent) * side * (frontFacing ? 1 : -1);
        s.normal = normalize(tangent * s.tangentNormal.x + bitangent * s.tangentNormal.y + facet.vertexNormal * s.tangentNormal.z);
    }
    return s;
}

// Irradiance / pi from the three directional lightmap layers. See bmap.h.
inline half3 lightmapIrradiance(constant Scene& scene, float2 uv, half3 n) {
    const half3 facing = saturate(half3(dot(n, half3(0.81649658h, 0, 0.57735027h)),
                                        dot(n, half3(-0.40824829h, 0.70710678h, 0.57735027h)),
                                        dot(n, half3(-0.40824829h, -0.70710678h, 0.57735027h))));
    half3 layerWeight = facing * facing;
    layerWeight /= layerWeight.x + layerWeight.y + layerWeight.z;
    const float2 size = float2(scene.lightmap.get_width(), scene.lightmap.get_height());
    const FilterTaps taps = bicubicTaps(uv, size);
    half3 sum = 0;
    for (uint layer = 0; layer < 3; ++layer) {
        half3 value = 0;
        for (uint i = 0; i < 4; ++i) value += taps.weight[i] * scene.lightmap.sample(linearClamp, taps.uv[i], layer, level(0)).rgb;
        sum += layerWeight[layer] * value;
    }
    return sum;
}

// What is different for a surface under water.
struct Arriving {
    half3 sun = 1, sky = 1;           // share of the light that gets there
    half dielectricReflectance = 0.04h;  // head-on
};

struct SunLight {
    half3 diffuse, specular;
};
inline SunLight sunLight(constant Scene& scene, thread const Surface& s, float3 view, half3 f0, half alpha, half3 visibility) {
    const float nDotL = saturate(dot(s.normal, scene.sunDirection));
    if (nDotL <= 0 || visibility.r + visibility.g + visibility.b <= 0) return {0, 0};
    const half3 arriving = half3(scene.sunRadiance) * half(nDotL) * visibility;
    const float3 halfway = normalize(view + scene.sunDirection);
    const float nDotV = max(abs(dot(s.normal, view)), 1e-3f);
    // The sun is a disc, not a point.
    const float discAlpha = saturate(alpha + 0.5f * scene.sunAngularRadius);
    const float lobe = distributionGgx(saturate(dot(s.normal, halfway)), discAlpha) * visibilitySmith(nDotL, nDotV, discAlpha) * M_PI_F;
    const half3 fresnel = fresnelSchlick(f0, half(saturate(dot(view, halfway))));
    return {arriving, half3(min(float3(arriving) * lobe * float3(fresnel), 20000.0f))};
}

// Size on the surface of what a pixel should average of the shadow.
inline float shadowFootprint(constant Frame& frame, float distance) { return distance * frame.pixelAngle * 0.7f; }

// Its loops go best before the rest, while the shader has little else to remember.
inline half sunVisibility(constant Scene& scene, constant Frame& frame, WorldVarying in, Facet facet) {
    return half(sunVisibility(scene, frame.eye + in.relative, facet.planeNormal, in.bulge, shadowFootprint(frame, length(in.relative))));
}

struct Shading {
    half3 diffuse, specular, emissive;
    half fresnel;  // average reflectance towards the viewer
};

inline Shading shade(constant Scene& scene, constant Frame& frame, constant DrawInfo& draw, WorldVarying in,
                     thread const Surface& s, bool lightmapped, Arriving arriving) {
    const float3 position = frame.eye + in.relative;
    const float distance = length(in.relative);
    const float3 view = -in.relative / distance;
    const half3 f0 = mix(half3(arriving.dielectricReflectance), s.baseColor, s.metallic);
    const half3 albedo = s.baseColor * (1 - s.metallic);
    const half alpha = widenAlpha(max(square(s.roughness), kMinAlpha), s.normalVariance);
    const half roughness = sqrt(alpha);

    const bool vertexLit = scene.materials[draw.material].bits & kMaterialVertexLight;
    const half3 irradiance = (vertexLit ? half3(in.tangent.xyz) : lightmapped ? lightmapIrradiance(scene, in.lightmapUv, s.tangentNormal)
                              : probeIrradiance(scene, draw, position, s.normal)) * arriving.sky;
    const SunLight sun = sunLight(scene, s, view, f0, alpha, arriving.sun);

    Shading out;
    out.emissive = s.emissive;
    out.diffuse = albedo * (irradiance * s.occlusion + sun.diffuse);

    out.specular = 0;
    out.fresnel = 0;
    if (max3(f0.r, f0.g, f0.b) < 0.02h) return out;

    const float nDotV = saturate(abs(dot(s.normal, view)));
    const half2 brdf = scene.environmentBrdf.sample(linearClamp, float2(nDotV, roughness)).rg;
    const half3 reflectance = f0 * brdf.x + brdf.y;
    // Light lost to multiple scattering between microfacets (Fdez-Aguera 2019).
    const half3 energy = 1 + f0 * (1 / max(brdf.x + brdf.y, 0.05h) - 1);
    float3 mirrored = reflect(-view, s.normal);
    mirrored = mix(mirrored, s.normal, float(alpha * alpha));
    Reflection reflection = sampleReflection(scene, draw, position, s.normal, mirrored, roughness);
    // The probe saw its surroundings from somewhere else. What reaches this point according to the
    // lightmap tells how much of that is blocked here. Sharp reflections already show the blocker.
    const half reaching = saturate(luminance(irradiance) / reflection.irradiance);
    const half blocked = mix(1.0h, reaching, smoothstep(0.05h, 0.5h, roughness) * 0.85h + 0.15h);
    const half horizon = square(saturate(1 + 1.2h * half(dot(mirrored, s.planeNormal))));
    const half cavity = saturate(pow(half(nDotV) + s.occlusion, exp2(-16 * roughness - 1)) - 1 + s.occlusion);
    out.specular = reflection.radiance * reflectance * energy * blocked * horizon * cavity + sun.specular * energy;
    out.fresnel = luminance(reflectance);
    return out;
}

inline half4 opaqueColor(WorldVarying in, bool frontFacing, constant Frame& frame, constant Scene& scene) {
    constant DrawInfo& draw = scene.draws[in.draw];
    const float3 position = frame.eye + in.relative;
    const float3 dx = dfdx(in.relative), dy = dfdy(in.relative);
    const float2 uvDx = dfdx(in.uv), uvDy = dfdy(in.uv);
    const bool submerged = !kMirror && scene.hasWater && position.z < scene.waterHeight;
    Submerged water;
    Arriving arriving;
    if (submerged) {
        water = submerge(scene, frame.eye, in.relative, dx, dy);
        // Stone refracts little more than water does, so there is hardly a boundary left to reflect.
        arriving = {water.sunlight, water.skylight, 0.004h};
        // Refraction moves the picture on the surface by as many pixels as the shift covers.
        const float3 shift = float3(water.shift, 0);
        const float xx = dot(dx, dx), xy = dot(dx, dy), yy = dot(dy, dy);
        const float2 along = float2(dot(shift, dx), dot(shift, dy));
        const float2 pixels = clamp(float2(yy * along.x - xy * along.y, xx * along.y - xy * along.x) / max(xx * yy - xy * xy, 1e-12f), -60.0f, 60.0f);
        in.uv += uvDx * pixels.x + uvDy * pixels.y;
    }
    const Facet facet = facetOf(in, frontFacing);
    const bool lit = !(scene.materials[draw.material].bits & kMaterialOnlyGlows);
    if (lit) arriving.sun *= sunVisibility(scene, frame, in, facet);
    const Surface s = evaluateSurface(in, facet, scene.materials[draw.material], frontFacing);
    const Shading shading = lit ? shade(scene, frame, draw, in, s, scene.hasLightmap, arriving) : Shading{0, 0, s.emissive, 0};
    half3 color = shading.diffuse + shading.specular + shading.emissive;
    half surfaceStrength = 1;
    if (submerged) {
        const half3 sky = probeIrradiance(scene, draw, position, float3(0, 0, 1));
        color = mix(deepWater(scene, water.entry, sky), color, water.toEye);
    }
    if (kMirror) {
        // Only the way from the water to the surface is foggy here. The water adds the rest.
        const float3 above = in.relative * ((position.z - scene.waterHeight) / max(in.relative.z, 1e-3f));
        const Fog fog = heightFog(scene, position - above, above);
        color = color * fog.transmittance + fog.inscatter;
    } else if (!kCapture) {
        const Fog fog = heightFog(scene, frame.eye, in.relative);
        color = color * fog.transmittance + fog.inscatter;
    }
    if (submerged && frame.eye.z > scene.waterHeight) {
        // Where the water is a few units deep its surface fades in. The surface will still take its
        // full share from what is behind it, so that share is given back here in advance.
        surfaceStrength = half(smoothstep(0.0f, kShoreDepth, scene.waterHeight - position.z));
        const half taken = min(waterFresnel(half(saturate(-in.relative.z / length(in.relative))), kTypicalSlope), 0.9h);
        color /= mix(1 - taken, 1.0h, surfaceStrength);
    }
    return half4(color, surfaceStrength);
}
fragment half4 opaqueFragment(WorldVarying in [[stage_in]], bool frontFacing [[front_facing]],
                              constant Frame& frame [[buffer(kSlotFrame)]],
                              constant Scene& scene [[buffer(kSlotScene)]]) {
    return opaqueColor(in, frontFacing, frame, scene);
}

// For pictures with holes, such as leaves and fences.
struct CutoutOut {
    half4 color [[color(0)]];
    uint samples [[sample_mask]];
};
fragment CutoutOut cutoutFragment(WorldVarying in [[stage_in]], bool frontFacing [[front_facing]],
                                  constant Frame& frame [[buffer(kSlotFrame)]],
                                  constant Scene& scene [[buffer(kSlotScene)]]) {
    constant Material& material = scene.materials[scene.draws[in.draw].material];
    // Averaging thins leaves out with the distance, which the second factor makes up for.
    const half alpha = material.baseColorMap.sample(materialSampler, in.uv).a * half(material.baseColor.a) *
                       (1 + 0.25h * half(material.baseColorMap.calculate_clamped_lod(materialSampler, in.uv)));
    const uint covered = uint(saturate((alpha - 0.5h) / max(fwidth(alpha), 1e-3h) + 0.5h) * 4 + 0.5h);
    if (covered == 0) discard_fragment();
    return {opaqueColor(in, frontFacing, frame, scene), (1u << covered) - 1};
}

// Colour added to, and colour multiplied with, what is behind.
struct BlendOut {
    half4 add [[color(0), index(0)]];
    half4 keep [[color(0), index(1)]];
};

fragment BlendOut glassFragment(WorldVarying in [[stage_in]], bool frontFacing [[front_facing]],
                                constant Frame& frame [[buffer(kSlotFrame)]],
                                constant Scene& scene [[buffer(kSlotScene)]]) {
    constant DrawInfo& draw = scene.draws[in.draw];
    const Facet facet = facetOf(in, frontFacing);
    const bool paint = scene.materials[draw.material].bits & kMaterialPaint, lit = !(scene.materials[draw.material].bits & kMaterialOnlyGlows);
    const Arriving arriving = {.sun = lit ? sunVisibility(scene, frame, in, facet) : 0};
    const Surface s = evaluateSurface(in, facet, scene.materials[draw.material], frontFacing);
    const Shading shading = lit ? shade(scene, frame, draw, in, s, paint && scene.hasLightmap, arriving) : Shading{0, 0, s.emissive, 0};
    // Opacity is the diffuse part of the pane, such as frosting or dirt. The rest tints what is behind.
    const half3 tint = mix(half3(1), s.baseColor, 0.85h) * (1 - s.opacity);
    const Fog fog = heightFog(scene, frame.eye, in.relative);
    if (paint) {
        const half3 color = (shading.diffuse + shading.specular + fog.inscatter / max(fog.transmittance, 1e-3h)) * s.opacity + shading.emissive;
        return {half4(color * fog.transmittance, 1), half4(half3(1 - s.opacity), 1)};
    }
    const half3 own = shading.diffuse * s.opacity + shading.specular + shading.emissive;
    const half3 keep = tint * (1 - shading.fresnel);
    return {half4(own * fog.transmittance + fog.inscatter * (1 - luminance(keep)), 1), half4(keep, 1)};
}

// ---- Water surface ----

// The mirrored scene as seen off a wave, blurred by the waves too small to see one by one.
// The result's w fades to 0 where the reflected point is outside the image.
inline half4 sampleMirror(constant Frame& frame, float3 position, float3 mirrored, float slopeDeviation, float nDotV) {
    // Reflected things are some way off, not at infinity. This distance only scales the ripples.
    const float reach = 500;
    const float3 below = position + float3(mirrored.xy, -mirrored.z) * reach - frame.eye;
    const float4 clip = frame.clipFromRelative * float4(below, 1);
    if (clip.w <= 0) return 0;
    const float2 uv = float2(clip.x, -clip.y) / clip.w * 0.5f + 0.5f;
    const float2 inside = saturate((0.5f - abs(uv - 0.5f)) * 14);
    // Seen at a grazing angle, waves smear reflections vertically far more than sideways.
    const float smear = min(2 * slopeDeviation / (frame.pixelAngle * frame.targetSize.y), 0.12f);
    const float2 up = normalize(float2(frame.up.z, -frame.right.z) + float2(0, -1e-4f)) * float2(-1, 1);
    const float aspect = frame.targetSize.y / frame.targetSize.x;
    const float2 vertical = float2(up.y * aspect, up.x) * smear;
    const float2 sideways = float2(up.x * aspect, -up.y) * smear * max(nDotV, 0.07f);
    constexpr sampler smearing(filter::linear, mip_filter::linear, address::clamp_to_edge, max_anisotropy(16));
    return half4(frame.mirror.sample(smearing, uv, gradient2d(sideways, vertical)).rgb, half(inside.x * inside.y));
}

fragment BlendOut waterFragment(WorldVarying in [[stage_in]],
                                constant Frame& frame [[buffer(kSlotFrame)]],
                                constant Scene& scene [[buffer(kSlotScene)]]) {
    constant DrawInfo& draw = scene.draws[in.draw];
    constant Material& material = scene.materials[draw.material];
    const float3 position = frame.eye + in.relative;
    const float distance = length(in.relative);
    const float3 view = -in.relative / distance;
    const bool below = view.z < 0;

    const Waves waves = wavesAt(scene, {position.xy, dfdx(in.relative.xy), dfdy(in.relative.xy), 0});
    Surface s;
    s.normal = normalize(float3(-waves.slope, 1)) * (below ? -1 : 1);
    // Waves that would face away from the viewer are hidden behind others.
    s.normal = normalize(s.normal + view * max(0.0f, 0.02f - dot(s.normal, view)));
    const half alpha = widenAlpha(max(square(half(material.roughness)), kMinAlpha), half(waves.variance));
    const half roughness = sqrt(alpha);
    const half3 f0 = 0.02h;

    const float nDotV = saturate(dot(s.normal, view));
    if (below) {
        const half3 water = deepWater(scene, frame.eye.xy, openSkyIrradiance(scene));
        const half3 through = half3(exp(-scene.waterExtinction * distance));
        const half fresnel = waterFresnelBelow(half(nDotV));
        return {half4(water * (1 - through * (1 - fresnel)), 1), half4(through * (1 - fresnel), 1)};
    }

    const half fresnel = waterFresnel(half(nDotV), alpha * M_SQRT1_2_H);  // a GGX lobe's slopes deviate by alpha / sqrt 2
    float3 mirrored = reflect(-view, s.normal);
    mirrored.z = abs(mirrored.z);
    half4 reflected = 0;
    if (frame.hasMirror) reflected = sampleMirror(frame, position, mirrored, sqrt(waves.variance), view.z);
    if (reflected.w < 1) {
        const half3 probe = sampleReflection(scene, draw, position, float3(0, 0, 1), mirrored, roughness).radiance;
        reflected.rgb = mix(probe, reflected.rgb, reflected.w);
    }
    half3 glint = sunLight(scene, s, view, f0, alpha, 1).specular;
    // Away from the sun's reflection there is nothing for a shadow to remove.
    if (luminance(glint) * half(frame.exposure) > 1e-3h) glint *= half(sunVisibility(scene, position, float3(0, 0, 1), 0, shadowFootprint(frame, distance)));

    const Fog fog = heightFog(scene, frame.eye, in.relative);
    const half3 own = reflected.rgb * fresnel + glint;
    return {half4(own * fog.transmittance + fog.inscatter * fresnel, 1), half4(half3(1 - fresnel), 1)};
}
