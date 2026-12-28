key:
let
  base = {
    system = "x86_64-linux";
    name = "mistake";
    builder = "/bin/sh";
    args = [ "-c" "echo yes > $out" ];
  };
  one = derivation base;
  lost = builtins.unsafeDiscardStringContext "${one}";
in {
  output = one.dev;
  path = builtins.storePath "plain text";
  dependency = derivation (base // {
    name = "lost";
    args = [ "-c" "read x < ${lost} && echo $x > $out" ];
  });
  system = derivation (base // { system = "linuz"; });
  algorithm = derivation (base // {
    outputHashAlgo = "sha256";
    outputHash = builtins.hashString "sha512" "yes";
  });
  duplicate = derivation (base // { outputs = [ "out" "out" ]; });
}.${key}
