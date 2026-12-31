C	{"jsonrpc":"2.0","method":"textDocument/didOpen","params":{"textDocument":{"uri":"file:///tmp/scene.pini","languageId":"pini","version":1,"text":"(点)\nx: I32 = 0\n\n形::func() -> (I32,):\n    if true:\n        return 1\n    return 0\n\n; 注释一\n; 注释二\n"}}}
S	{"jsonrpc":"2.0","method":"textDocument/publishDiagnostics","params":{"uri":"file:///tmp/scene.pini","version":1,"diagnostics":[]}}
C	{"method":"textDocument/foldingRange","params":{"textDocument":{"uri":"file:///tmp/scene.pini"}},"jsonrpc":"2.0","id":10}
S	{"jsonrpc":"2.0","id":10,"result":[{"startLine":0,"endLine":1,"kind":"region"},{"startLine":3,"endLine":6,"kind":"region"},{"startLine":4,"endLine":5,"kind":"region"},{"startLine":8,"endLine":9,"kind":"comment"}]}
