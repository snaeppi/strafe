file(GLOB core_sources CONFIGURE_DEPENDS src/*.cpp)
add_library(bhop_core STATIC ${core_sources})
target_include_directories(bhop_core PUBLIC include)

add_executable(simulate tools/simulate.cpp)
target_link_libraries(simulate PRIVATE bhop_core)

add_executable(core_bench tools/bench.cpp)
target_link_libraries(core_bench PRIVATE bhop_core)

find_package(Python3 REQUIRED COMPONENTS Interpreter)
set(repo ${CMAKE_CURRENT_SOURCE_DIR}/..)
set(testroom ${CMAKE_CURRENT_BINARY_DIR}/testroom)
add_custom_command(
  OUTPUT ${testroom}/map.bmap
  COMMAND ${Python3_EXECUTABLE} ${repo}/maps/testroom/make.py ${testroom}
  DEPENDS ${repo}/maps/testroom/make.py ${repo}/tools/mapkit/bmap.py)

file(GLOB core_tests CONFIGURE_DEPENDS tests/*.cpp)
add_executable(core_tests ${core_tests} ${testroom}/map.bmap)
target_link_libraries(core_tests PRIVATE bhop_core)
target_compile_definitions(core_tests PRIVATE TESTROOM_MAP="${testroom}/map.bmap")
add_test(NAME core COMMAND core_tests)
