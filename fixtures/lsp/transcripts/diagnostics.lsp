C	{"jsonrpc":"2.0","method":"textDocument/didOpen","params":{"textDocument":{"uri":"file:///tmp/bad.pini","languageId":"pini","version":1,"text":"形|func( -> ():\n    return\n"}}}
S	{"jsonrpc":"2.0","method":"textDocument/publishDiagnostics","params":{"uri":"file:///tmp/bad.pini","version":1,"diagnostics":[{"range":{"start":{"line":0,"character":10},"end":{"line":0,"character":12}},"severity":1,"code":"E2-012","source":"pini","message":"missing parameter name"},{"range":{"start":{"line":0,"character":13},"end":{"line":0,"character":14}},"severity":1,"code":"E2-012","source":"pini","message":"missing parameter name"}]}}
C	{"jsonrpc":"2.0","id":10,"method":"textDocument/semanticTokens/full","params":{"textDocument":{"uri":"file:///tmp/bad.pini"}}}
S	{"jsonrpc":"2.0","id":10,"result":{"data":[0,0,3,11,1,0,3,1,17,0,0,1,4,13,0,1,4,6,13,0]}}
C	{"jsonrpc":"2.0","method":"textDocument/didChange","params":{"textDocument":{"uri":"file:///tmp/bad.pini","version":2},"contentChanges":[{"text":"形|func() -> ():\n    return\n"}]}}
S	{"jsonrpc":"2.0","method":"textDocument/publishDiagnostics","params":{"uri":"file:///tmp/bad.pini","version":2,"diagnostics":[]}}
