// WSH pipes can use the OEM code page. ASCII JSON escapes preserve all Unicode.
function readRequest() {
    return JSON.parse(WScript.StdIn.ReadAll());
}
function reply(object) {
    WScript.StdOut.Write(JSON.stringify(object).replace(/[^\x20-\x7e]/g, function (c) {
        return "\\u" + ("0000" + c.charCodeAt(0).toString(16)).slice(-4);
    }));
}
