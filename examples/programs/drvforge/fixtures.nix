through:
let
  shell = name: script: extra: derivation ({
    inherit name;
    system = "x86_64-linux";
    builder = "/bin/sh";
    args = [ "-c" script ];
  } // extra);
  seed = shell "seed" "echo red > $out" {};
  stem = shell "stem" "read x < ${seed}; echo $x green > $out" {};
  leaf = shell "leaf" "read x < ${stem}; echo $x blue > $out" {};
  pin = mode: hash: { outputHashMode = mode; outputHashAlgo = "sha256"; outputHash = hash; };
  fetch = shell "fetch" "/root/.nix-profile/bin/curl -fsS file:///tmp/forge.txt -o $out"
    (pin "flat" (builtins.hashString "sha256" "violet\n"));
  # nix-hash --type sha256 on a regular file containing violet and a newline
  packed = shell "packed" "read x < ${fetch}; echo $x  > $out"
    (pin "recursive" "956adcc813badbc5e21dfb498e578d6604fe481a63589e4341e1914d3e977331");
  checked = shell "check-pin" "read x < ${packed}; echo $x ok > $out" {};
in [
  (shell "empty" "" {})
  (shell "hello" "echo hello > \"$out\"" {})
  (shell "escapes" "a\tb\n\"c\"\r\\" {})
  (shell "unicode" "echo λ" {})
  (shell "fields" "echo ok" { z = "last"; a = "first"; })
] ++ (if through >= 3 then [
  (shell "two" "echo hello > $out" { outputs = [ "out" "dev" ]; })
] else [])
++ (if through >= 5 then [ seed stem leaf ] else [])
++ (if through >= 6 then [ fetch packed checked ] else [])
