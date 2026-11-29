// ffif64 — C 标准库没有接收 double(*)(double) 的符号，这里补一个只做转发的。
// 构建：cc -shared -o libffif64.dylib ffi_f64.c（Linux 加 -fPIC，后缀 .so）

double ffi_f64_apply(double (*f)(double), double x) { return f(x); }
