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
