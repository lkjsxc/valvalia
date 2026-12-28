through:
let
  shell = name: script: extra: derivation ({
    inherit name;
    system = "x86_64-linux";
    builder = "/bin/sh";
    args = [ "-c" script ];
  } // extra);
in [
  (shell "empty" "" {})
  (shell "hello" "echo hello > \"$out\"" {})
  (shell "escapes" "a\tb\n\"c\"\r\\" {})
  (shell "unicode" "echo λ" {})
  (shell "fields" "echo ok" { z = "last"; a = "first"; })
] ++ (if through >= 3 then [
  (shell "two" "echo hello > $out" { outputs = [ "out" "dev" ]; })
] else [])
