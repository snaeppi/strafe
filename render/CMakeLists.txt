# Shaders compile to one metallib that is linked into the library as data.
file(GLOB shader_sources CONFIGURE_DEPENDS shaders/*.metal)
file(GLOB shader_headers CONFIGURE_DEPENDS shaders/*.h)
set(shader_objects)
foreach(source ${shader_sources})
  get_filename_component(name ${source} NAME_WE)
  set(object ${CMAKE_CURRENT_BINARY_DIR}/${name}.air)
  add_custom_command(
    OUTPUT ${object}
    COMMAND xcrun -sdk macosx metal -std=metal4.0 -mmacosx-version-min=26.0 -O2 -Wall -Wextra -Werror
            "$<$<CONFIG:Debug>:-gline-tables-only;-frecord-sources>" -c ${source} -o ${object}
    DEPENDS ${source} ${shader_headers}
    COMMENT "Compiling ${name}.metal" COMMAND_EXPAND_LISTS VERBATIM)
  list(APPEND shader_objects ${object})
endforeach()
set(metallib ${CMAKE_CURRENT_BINARY_DIR}/bhop.metallib)
add_custom_command(OUTPUT ${metallib}
  COMMAND xcrun -sdk macosx metal ${shader_objects} -o ${metallib}
  DEPENDS ${shader_objects} COMMENT "Linking bhop.metallib" VERBATIM)

file(GLOB render_sources CONFIGURE_DEPENDS src/*.mm src/*.cpp)
add_library(bhop_render STATIC ${render_sources} src/metallib.c)
set_source_files_properties(src/metallib.c PROPERTIES
  OBJECT_DEPENDS ${metallib}
  COMPILE_DEFINITIONS "BHOP_METALLIB_PATH=\"${metallib}\"")
target_include_directories(bhop_render PUBLIC include ${CMAKE_SOURCE_DIR}/core/include)
target_compile_options(bhop_render PRIVATE -Werror)
target_link_libraries(bhop_render PUBLIC "-framework Metal" "-framework QuartzCore" "-framework Foundation"
  PRIVATE "-framework Accelerate" "-framework ImageIO" "-framework CoreGraphics" compression z)

add_executable(shot tools/shot.mm tools/offscreen.mm)
target_include_directories(shot PRIVATE src tools)
target_link_libraries(shot PRIVATE bhop_render "-framework ImageIO" "-framework CoreGraphics" "-framework UniformTypeIdentifiers")

# Packing maps for shipping and importing. Playing needs none of this. third_party/README.md has the licence.
file(GLOB astcenc_sources CONFIGURE_DEPENDS third_party/astcenc/*.cpp)
add_library(astcenc STATIC ${astcenc_sources})
target_include_directories(astcenc SYSTEM PUBLIC third_party/astcenc)
target_compile_definitions(astcenc PRIVATE ASTCENC_NEON=1 ASTCENC_SVE=0 ASTCENC_SSE=0 ASTCENC_AVX=0 ASTCENC_POPCNT=0 ASTCENC_F16C=0)
target_compile_options(astcenc PRIVATE -w -O3)
add_library(bhop_pack STATIC tools/pack.mm tools/texture_encoder.mm tools/bc5.cpp tools/bc6h.cpp)
target_include_directories(bhop_pack PUBLIC tools PRIVATE src)
target_compile_options(bhop_pack PRIVATE -O2)
target_link_libraries(bhop_pack PUBLIC bhop_render PRIVATE astcenc compression z)

# check.h and main.cpp are the core module's.
set(test_support ${CMAKE_SOURCE_DIR}/core/tests)
add_executable(render_tests tests/render_test.mm tests/test_map.mm tools/offscreen.mm ${test_support}/main.cpp)
target_include_directories(render_tests PRIVATE src tools ${test_support})
target_link_libraries(render_tests PRIVATE bhop_pack "-framework ImageIO" "-framework CoreGraphics" "-framework UniformTypeIdentifiers")
add_test(NAME render COMMAND render_tests)
