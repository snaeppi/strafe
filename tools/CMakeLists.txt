# The importer of community maps runs inside Blender, and so do its tests.
find_program(BLENDER blender PATHS /Applications/Blender.app/Contents/MacOS)
if(BLENDER)
  add_test(NAME import COMMAND ${BLENDER} -b --factory-startup --python-exit-code 1 --python ${CMAKE_CURRENT_SOURCE_DIR}/mapimport/test_import.py)
endif()
