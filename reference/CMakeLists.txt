add_executable(reference_compare compare.cpp)
target_link_libraries(reference_compare PRIVATE bhop_core)
add_test(NAME reference COMMAND reference_compare ${CMAKE_CURRENT_SOURCE_DIR})
