// The compiled shaders travel inside the library, so nothing has to be found at run time.
__asm__(
    ".section __DATA,__const\n"
    ".globl _bhop_metallib_begin\n"
    ".globl _bhop_metallib_end\n"
    ".p2align 4\n"
    "_bhop_metallib_begin:\n"
    ".incbin \"" BHOP_METALLIB_PATH "\"\n"
    "_bhop_metallib_end:\n"
    ".byte 0\n"
    ".text\n");
