C	{"jsonrpc":"2.0","id":1,"method":"initialize","params":{"capabilities":{"general":{"positionEncodings":["utf-8","utf-16"]}}}}
S	{"jsonrpc":"2.0","id":1,"result":{"capabilities":{"positionEncoding":"utf-8","textDocumentSync":{"openClose":true,"change":2,"save":true},"documentSymbolProvider":true,"foldingRangeProvider":true,"selectionRangeProvider":true,"documentLinkProvider":{"resolveProvider":false},"semanticTokensProvider":{"legend":{"tokenTypes":["namespace","type","class","enum","interface","struct","typeParameter","parameter","variable","property","enumMember","function","method","keyword","comment","string","number","operator","macro","decorator"],"tokenModifiers":["declaration","definition","readonly","static","deprecated","documentation","defaultLibrary"]},"full":true,"range":true}},"serverInfo":{"name":"pini-lsp","version":"0.56.0"}}}
C	{"jsonrpc":"2.0","method":"initialized","params":{}}
C	{"jsonrpc":"2.0","method":"textDocument/didOpen","params":{"textDocument":{"uri":"file:///tmp/a.pini","languageId":"pini","version":1,"text":"main|func() -> ():\n    return\n"}}}
S	{"jsonrpc":"2.0","method":"textDocument/publishDiagnostics","params":{"uri":"file:///tmp/a.pini","version":1,"diagnostics":[]}}
C	{"jsonrpc":"2.0","id":2,"method":"shutdown"}
S	{"jsonrpc":"2.0","id":2,"result":null}
C	{"jsonrpc":"2.0","method":"exit"}
