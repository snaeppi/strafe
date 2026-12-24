set(STRAFE_NAME "Strafe")  # the only place that knows the game's name
set(STRAFE_IDENTIFIER "io.github.snaeppi.strafe")
set(STRAFE_VERSION "1.0")

# Rules, state and sound without any Apple API, so that tests can run them directly.
file(GLOB game_sources CONFIGURE_DEPENDS game/*.cpp audio/*.cpp shell/options.cpp)
add_library(strafe_game STATIC ${game_sources})
target_include_directories(strafe_game PUBLIC ${CMAKE_CURRENT_SOURCE_DIR})
target_link_libraries(strafe_game PUBLIC bhop_core)

add_library(strafe_files STATIC shell/store.mm shell/maps.mm)
target_link_libraries(strafe_files PUBLIC strafe_game "-framework Foundation")

# CMake does not pass the deployment version to swiftc, which then guesses one from the Mac it runs on.
set(swift_target "SHELL:-target arm64-apple-macosx${CMAKE_OSX_DEPLOYMENT_TARGET}")

# The menus. Swift sees the shell only through bridge.h, and the shell sees StrafeUI-Swift.h.
file(GLOB ui_sources CONFIGURE_DEPENDS ui/*.swift)
set(ui_header ${CMAKE_CURRENT_BINARY_DIR}/StrafeUI-Swift.h)
add_library(StrafeUI STATIC ${ui_sources})
set_target_properties(StrafeUI PROPERTIES Swift_MODULE_NAME StrafeUI Swift_LANGUAGE_VERSION 5)
target_compile_options(StrafeUI PRIVATE ${swift_target}
  "SHELL:-import-objc-header ${CMAKE_CURRENT_SOURCE_DIR}/shell/bridge.h"
  "SHELL:-emit-objc-header-path ${ui_header}"
  -parse-as-library)
set_property(TARGET StrafeUI APPEND PROPERTY OBJECT_DEPENDS ${CMAKE_CURRENT_SOURCE_DIR}/shell/bridge.h)
# swiftc writes the header as a side effect that CMake cannot see, so say where it comes from.
add_custom_command(OUTPUT ${ui_header} DEPENDS StrafeUI COMMAND ${CMAKE_COMMAND} -E touch_nocreate ${ui_header} VERBATIM)
set_source_files_properties(shell/app_controller.mm PROPERTIES OBJECT_DEPENDS ${ui_header})

if(TARGET bhop_render)
  file(GLOB shell_sources CONFIGURE_DEPENDS shell/*.mm)
  list(REMOVE_ITEM shell_sources ${CMAKE_CURRENT_SOURCE_DIR}/shell/store.mm ${CMAKE_CURRENT_SOURCE_DIR}/shell/maps.mm)
  add_executable(strafe MACOSX_BUNDLE ${shell_sources} resources/AppIcon.icns)
  set_source_files_properties(resources/AppIcon.icns PROPERTIES MACOSX_PACKAGE_LOCATION Resources)
  set_target_properties(strafe PROPERTIES
    OUTPUT_NAME ${STRAFE_NAME}
    LINKER_LANGUAGE Swift
    MACOSX_BUNDLE_INFO_PLIST ${CMAKE_CURRENT_SOURCE_DIR}/resources/Info.plist.in)
  target_compile_definitions(strafe PRIVATE $<$<COMPILE_LANGUAGE:OBJCXX>:STRAFE_NAME="${STRAFE_NAME}">)
  target_include_directories(strafe PRIVATE ${CMAKE_CURRENT_BINARY_DIR})
  target_link_options(strafe PRIVATE ${swift_target})
  if(CMAKE_CXX_FLAGS MATCHES "-fsanitize=address")  # swiftc links, and has its own names for the flags
    target_link_options(strafe PRIVATE -sanitize=address -sanitize=undefined)
  endif()
  target_link_libraries(strafe PRIVATE StrafeUI strafe_files bhop_render bhop_pack
    "-framework AppKit" "-framework SwiftUI" "-framework AVFAudio" "-framework Carbon" "-framework CoreText"
    "-framework GameController" "-framework ImageIO" "-framework IOKit" "-framework UniformTypeIdentifiers")

  # Maps are data that other tools build, so copying them is a step of its own that always runs.
  set(app_bundle $<TARGET_BUNDLE_DIR:strafe>)
  add_custom_target(strafe_app ALL
    COMMAND ${CMAKE_CURRENT_SOURCE_DIR}/tools/package.sh ${app_bundle} ${BHOP_MAPS_DIR} ${STRAFE_NAME}
            ${PROJECT_SOURCE_DIR}/build/cache/packed ${PROJECT_SOURCE_DIR}/tools
    DEPENDS strafe tools/package.sh COMMENT "Packaging ${STRAFE_NAME}.app" VERBATIM)
endif()

add_executable(sound_demo EXCLUDE_FROM_ALL tools/sound_demo.cpp)
target_link_libraries(sound_demo PRIVATE strafe_game)

# For tests only, never a part of the app.
add_executable(virtual_display EXCLUDE_FROM_ALL tools/virtual_display.mm)
target_link_libraries(virtual_display PRIVATE "-framework Foundation" "-framework CoreGraphics" "-framework ColorSync")

# A small map of plain Python, so that the tests need no built maps.
find_package(Python3 REQUIRED COMPONENTS Interpreter)
set(test_map ${CMAKE_CURRENT_BINARY_DIR}/testroom/map.bmap)
add_custom_command(OUTPUT ${test_map}
  COMMAND Python3::Interpreter -B ${PROJECT_SOURCE_DIR}/maps/testroom/make.py ${CMAKE_CURRENT_BINARY_DIR}/testroom
  DEPENDS ${PROJECT_SOURCE_DIR}/maps/testroom/make.py ${PROJECT_SOURCE_DIR}/tools/mapkit/bmap.py VERBATIM)
add_custom_target(test_map DEPENDS ${test_map})

file(GLOB app_tests CONFIGURE_DEPENDS tests/*.cpp tests/*.mm)
add_executable(app_tests ${app_tests} shell/frame_target.mm)
target_link_libraries(app_tests PRIVATE strafe_files "-framework QuartzCore")
target_compile_definitions(app_tests PRIVATE TEST_MAP="${test_map}")
add_dependencies(app_tests test_map)
add_test(NAME app COMMAND app_tests)

if(TARGET bhop_render)
  add_executable(loop_tests tests/loop/game_loop_test.mm tests/main.cpp shell/game_loop.mm shell/frame_target.mm shell/hud.mm shell/glyphs.mm)
  target_link_libraries(loop_tests PRIVATE strafe_game bhop_render "-framework AppKit" "-framework Carbon" "-framework CoreText")
  target_compile_definitions(loop_tests PRIVATE TEST_MAP="${test_map}")
  add_dependencies(loop_tests test_map)
  add_test(NAME loop COMMAND loop_tests)
endif()

# The real menus in a window that nobody sees, driven with clicks and keys.
file(GLOB ui_tests CONFIGURE_DEPENDS tests/*.swift)
add_executable(ui_tests ${ui_tests} ${ui_sources} shell/bridge.mm)
target_include_directories(ui_tests PRIVATE ${CMAKE_CURRENT_SOURCE_DIR})
target_compile_options(ui_tests PRIVATE $<$<COMPILE_LANGUAGE:Swift>:${swift_target}>
  "$<$<COMPILE_LANGUAGE:Swift>:SHELL:-import-objc-header ${CMAKE_CURRENT_SOURCE_DIR}/shell/bridge.h>"
  $<$<COMPILE_LANGUAGE:Swift>:-parse-as-library>)
set_target_properties(ui_tests PROPERTIES Swift_LANGUAGE_VERSION 5)
target_link_options(ui_tests PRIVATE ${swift_target})
target_link_libraries(ui_tests PRIVATE "-framework AppKit" "-framework SwiftUI")
foreach(part maps leaving settings picture keys lists loading)
  add_test(NAME ui_${part} COMMAND ui_tests ${part})
endforeach()
