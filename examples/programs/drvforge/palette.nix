let
  shell = builder: name: script: extra: derivation ({
    inherit builder name;
    system = "x86_64-linux";
    args = [ "-c" script ];
  } // extra);
  boot = shell "/bin/sh" "bootstrap"
    "printf '#!/bin/sh\nexec /bin/sh \"$@\"\n' > $out; /root/.nix-profile/bin/chmod +x $out" {};
  pigment = name: color: extra:
    shell boot name "echo $color > $out" ({ inherit color; } // extra);
  mix = name: a: b:
    shell boot name "read a < ${a}; read b < ${b}; echo $a+$b > $out" {};
  red = pigment "red" "scarlet" { color = "ruby"; };
  blue = pigment "blue" "azure" {};
  yellow = pigment "yellow" "lemon" {};
  purple = mix "purple" red blue;
  green = mix "green" blue yellow;
  orange = mix "orange" yellow red;
  warm = mix "warm" orange red;
  cool = mix "cool" purple green;
  swatch = mix "swatch" warm cool;
in [ boot red blue yellow purple green orange warm cool swatch ]
