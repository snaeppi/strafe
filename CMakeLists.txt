cmake_minimum_required(VERSION 3.28)
set(CMAKE_OSX_DEPLOYMENT_TARGET 26.0 CACHE STRING "")
set(CMAKE_OSX_ARCHITECTURES arm64 CACHE STRING "")
project(bhop LANGUAGES C CXX OBJC OBJCXX Swift)

set(CMAKE_CXX_STANDARD 20)
set(CMAKE_CXX_STANDARD_REQUIRED ON)
set(CMAKE_OBJCXX_STANDARD 20)
set(CMAKE_EXPORT_COMPILE_COMMANDS ON)
add_compile_options("$<$<COMPILE_LANGUAGE:C,CXX,OBJC,OBJCXX>:-Wall;-Wextra;-Wshadow>"
                    "$<$<COMPILE_LANGUAGE:OBJC,OBJCXX>:-fobjc-arc>")
# Replays must give the same result in every build, so forbid fused and reordered float math.
add_compile_options("$<$<COMPILE_LANGUAGE:C,CXX>:-ffp-contract=off>")
# The app must not tell where it was built.
add_compile_options("$<$<COMPILE_LANGUAGE:C,CXX,OBJC,OBJCXX>:-ffile-prefix-map=${CMAKE_SOURCE_DIR}=.>"
                    "$<$<COMPILE_LANGUAGE:Swift>:SHELL:-file-prefix-map ${CMAKE_SOURCE_DIR}=.>")
enable_testing()

set(BHOP_MAPS_DIR "${CMAKE_SOURCE_DIR}/build/maps" CACHE PATH "Built maps")
foreach(module core render bot app reference tools)
  if(EXISTS "${CMAKE_SOURCE_DIR}/${module}/CMakeLists.txt")
    add_subdirectory(${module})
  endif()
endforeach()
