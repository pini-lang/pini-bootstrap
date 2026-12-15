C	{"jsonrpc":"2.0","method":"textDocument/didOpen","params":{"textDocument":{"uri":"file:///tmp/scene.pini","languageId":"pini","version":1,"text":"形|func() -> (I32,):\n    let 值: I32 = 1\n    let 文: String = \"值\\(值)\"\n    return 值\n"}}}
S	{"jsonrpc":"2.0","method":"textDocument/publishDiagnostics","params":{"uri":"file:///tmp/scene.pini","version":1,"diagnostics":[]}}
C	{"method":"textDocument/semanticTokens/full","jsonrpc":"2.0","id":10,"params":{"textDocument":{"uri":"file:///tmp/scene.pini"}}}
S	{"jsonrpc":"2.0","id":10,"result":{"data":[0,0,3,11,1,0,3,1,17,0,0,1,4,13,0,0,11,3,8,0,1,4,3,13,0,0,4,3,8,0,0,5,3,8,0,0,4,1,17,0,0,2,1,16,0,1,4,3,13,0,0,4,3,8,0,0,5,6,8,0,0,7,1,17,0,0,2,11,15,0,1,4,6,13,0,0,7,3,8,0]}}
C	{"method":"textDocument/semanticTokens/range","params":{"range":{"start":{"line":1,"character":0},"end":{"line":1,"character":18}},"textDocument":{"uri":"file:///tmp/scene.pini"}},"jsonrpc":"2.0","id":11}
S	{"jsonrpc":"2.0","id":11,"result":{"data":[1,4,3,13,0,0,4,3,8,0,0,5,3,8,0,0,4,1,17,0]}}
