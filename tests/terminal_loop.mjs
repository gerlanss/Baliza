// Synthetic tool events only. No invocation of the commands in these fixtures.
import assert from "node:assert/strict";
import {
  listingProbe, probe as search, terminalNotice, terminalProbe, TerminalLoop, terminalStop,
} from "../baliza/resources/search-loop.mjs";

const quiet = {warn:false, stop:false};
const warning = {warn:true, stop:false};
const stopped = {warn:false, stop:true};
const cwd = "C:\\work\\private fixture";
const script = '$items = Get-ChildItem -Force -Path "' + cwd +
  '"; "count=$($items.Count)"; $items | ForEach-Object { $_.FullName }';
const probe = (command, tool="pwsh") => terminalProbe(tool, {command});
const harness = terminalProbe("pwsh", JSON.stringify({command:script, description:"ignored"}));
assert.deepEqual(harness, probe(script));
assert.equal(harness.listing, true);
assert.deepEqual(Object.keys(harness).sort(), ["hash", "listing"]);
assert.match(harness.hash, /^[a-f0-9]{64}$/);
assert.notEqual(harness.hash, probe(script + " ").hash);
assert.notEqual(harness.hash, terminalProbe("pwsh", {command:script, cwd}).hash);
assert.notEqual(harness.hash, probe(script, "powershell").hash);
const combined = "Get-Location | Out-String; Get-ChildItem -Force -Name";
const listing = terminalProbe("pwsh",{command:combined,workdir:cwd});
assert.equal(listing.listing,true);
assert.deepEqual(terminalProbe("pwsh",{command:combined,workdir:cwd+"\\"}),listing);
assert.notDeepEqual(terminalProbe("pwsh",{command:combined,workdir:cwd+"2"}),listing);
assert.equal(probe(combined+"; npm run build"),null);
assert.equal(probe("Get-Location; Set-Content file data"),null);

const loop = new TerminalLoop();
for (let i=1; i<=75; i++) {
  const result = loop.add(harness, "count=0\r\n", {cwd, duration:i});
  assert.deepEqual(result, i===3 ? warning : i===5 ? stopped : quiet);
}
assert.equal(JSON.stringify(loop), "{}");
for (const message of [terminalNotice, terminalStop]) {
  assert.ok(Buffer.byteLength(message) <= 300);
  assert.ok(!message.includes(cwd));
}

for (const [tool, command] of [
  ["PowerShell.exe", "Get-ChildItem -Recurse | Select-Object -ExpandProperty FullName"],
  ["pwsh", "$files = gci -File\n$files.Count"], ["cmd", "dir /B"],
  ["bash", "ls -la"], ["terminal", "cmd /c dir"], ["shell", "tree src"],
  ["exec_command", "ls"], ["run_in_terminal", "bash -c 'ls -A'"],
]) {
  const query = terminalProbe(tool, {cmd:command});
  assert.ok(query?.listing, command);
  for (const text of ["", "0", "(no output)", "count=0\r\n", "a.txt\nb.txt\n", "a".repeat(10000)]) {
    const events = new TerminalLoop();
    for (let i=1; i<=6; i++) {
      assert.deepEqual(events.add(query, text), i===3 ? warning : i===5 ? stopped : quiet);
    }
  }
}

const a = probe("ls -l", "bash");
const b = probe("dir /B", "cmd");
const alternating = new TerminalLoop();
for (let i=0; i<16; i++) {
  const result = i%2 ? alternating.add(b, "b") : alternating.add(a, "a");
  assert.deepEqual(result, i===3 ? warning : i===5 ? stopped : quiet);
}

for (const command of ["grep -r needle src", "cat README.md", "Get-Content a.txt", "rg --files"]) {
  const inspect = probe(command);
  const events = new TerminalLoop();
  for (let i=1; i<=8; i++) {
    assert.deepEqual(events.add(inspect, undefined, {}, {code:"EACCES", message:"denied"}),
      i===3 ? warning : quiet);
  }
}

for (const interrupt of [
  [null, ""], [a, undefined], [a, "hit"], [a, "", {truncated:true}],
  [a, "", {running:true}], [a, "", {cwd}], [a, "", {exit:1}], [a, "", {}, true],
]) {
  const events = new TerminalLoop();
  assert.deepEqual(events.add(a, ""), quiet);
  assert.deepEqual(events.add(a, ""), quiet);
  assert.deepEqual(events.add(...interrupt), quiet);
  assert.deepEqual(events.add(a, ""), quiet);
  assert.deepEqual(events.add(a, ""), quiet);
  assert.deepEqual(events.add(a, ""), warning);
}
const changing = new TerminalLoop();
for (let i=0; i<16; i++) assert.deepEqual(changing.add(a, String(i%2)), quiet);

// Useful results, then a mixture of empty searches and known matches. A
// previously seen list cannot disguise an unchanged workspace as progress.
for (const progress of [false, true]) {
  const scan = new TerminalLoop();
  const patterns = ["*", "*.js", "*.css", "*.py", "*.js", "*.js", "*.js", "*", "*.js"];
  for (const [i,pattern] of patterns.entries()) {
    const hit = pattern === "*" || pattern === "*.py";
    const result = hit ? "main.py" + (progress && i === 7 ? "\nnew.py" : "") : "No files found";
    const query = listingProbe(search("glob",{pattern}), result, {}, null, scan.listing);
    assert.deepEqual(scan.add(query,result), i===6 ? warning : i===8 && !progress ? stopped : quiet);
  }
}

for (const command of [
  "git status", "npm test", "pytest", "npm run build", "Get-Process", "tail -f log",
  "curl localhost", "ls | xargs rm", "ls && npm test", "ls > out", "ls $(touch test)",
  "find . -delete", "find . -exec touch {} +", "rg --pre filter x", "ls\nsleep 5",
  "Get-ChildItem | ForEach-Object { Remove-Item $_ }", "dir; git status", "ls; ls",
  "Set-Content x y", "Get-Content a | Set-Content b", "Get-ChildItem | Out-File out",
]) assert.equal(probe(command), null, command);
assert.equal(terminalProbe("read", {command:"ls"}), null);
assert.equal(terminalProbe("bash", "malformed{"), null);
assert.equal(terminalProbe("bash", {command:123}), null);
assert.equal(terminalProbe(null, {}), null);
