count:
builtins.genList (i: derivation {
  name = "item-${toString i}";
  system = "x86_64-linux";
  builder = "/bin/sh";
  args = [ "-c" "echo ok > $out" ];
}) count
