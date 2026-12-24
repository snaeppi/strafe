file(GLOB bot_sources CONFIGURE_DEPENDS src/*.cpp)
list(FILTER bot_sources EXCLUDE REGEX "/main\\.cpp$")
add_library(bhop_bot STATIC ${bot_sources})
target_include_directories(bhop_bot PUBLIC src)
target_link_libraries(bhop_bot PUBLIC bhop_core)

add_executable(bot src/main.cpp)
target_link_libraries(bot PRIVATE bhop_bot)

find_package(Python3 REQUIRED COMPONENTS Interpreter)
set(repo ${CMAKE_CURRENT_SOURCE_DIR}/..)
set(test_maps ${CMAKE_CURRENT_BINARY_DIR}/maps)
add_custom_command(
  OUTPUT ${test_maps}/made
  COMMAND ${Python3_EXECUTABLE} ${CMAKE_CURRENT_SOURCE_DIR}/tests/make_maps.py ${test_maps} mixed detour wide_gap high_step high_checkpoint
  COMMAND ${Python3_EXECUTABLE} ${repo}/maps/testroom/make.py ${test_maps}/testroom
  COMMAND ${CMAKE_COMMAND} -E copy ${CMAKE_CURRENT_SOURCE_DIR}/tests/testroom_route.txt ${test_maps}/testroom/route.txt
  COMMAND ${CMAKE_COMMAND} -E touch ${test_maps}/made
  DEPENDS tests/make_maps.py tests/testroom_route.txt ${repo}/maps/testroom/make.py ${repo}/tools/mapkit/bmap.py)

# The test macros and main() are those of core.
add_executable(bot_tests tests/bot_test.cpp ${repo}/core/tests/main.cpp ${test_maps}/made)
target_include_directories(bot_tests PRIVATE ${repo}/core/tests)
target_link_libraries(bot_tests PRIVATE bhop_bot)
target_compile_definitions(bot_tests PRIVATE TEST_MAPS="${test_maps}")
add_test(NAME bot COMMAND bot_tests)
# The program checks its own output and fails if the saved replay does not finish.
add_test(NAME bot_saves_a_verified_run
  COMMAND bot ${test_maps}/mixed -o ${test_maps}/mixed.replay --seconds 0.5 --report)
