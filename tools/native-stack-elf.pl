#!/usr/bin/perl
# Decode the guard branches in the RX segment. The RW segment may contain
# another complete executable (the authenticated child).
use strict;
use warnings;
my @names = qw(open_beneath grant_open file_open file_readonly open_directory
    rename rename_new identity process_try_wait child_wait child_drop process_spawn listen accept address
    image_open image_drop image_spawn ready
    send receive send_file receive_file terminate worker_drop wait map_readonly region_drop buffer);
my @frames = (256, 4096, undef, 160, undef,
    48, 40, 160, 16, 32, 16, 144, 16, 0, 32,
    96, 16, 352, 64, 160, 160, 192, 192, 32, 16, 32, 208, 16, 64);

for my $path (@ARGV) {
    open my $fh, '<:raw', $path or die "$path: $!";
    my $code = do {local $/; <$fh>};
    die "unexpected ELF" unless substr($code, 0, 6) eq "\x7fELF\x02\x01" &&
        unpack('V', substr($code, 64, 4)) == 1 && unpack('V', substr($code, 68, 4)) == 5;
    my $base = unpack('Q<', substr($code, 80, 8));
    my $size = unpack('Q<', substr($code, 96, 8));
    die "invalid RX segment" if $size > length($code);
    $code = substr($code, 0, $size);
    my $expect = sub {
        my ($at, $hex) = @_;
        die sprintf("%s: expected %s at %#x\n", $path, $hex, $at)
            if $at < 0 || substr($code, $at, length($hex)/2) ne pack('H*', $hex);
    };
    my $target = sub { $_[0] + unpack('l<', substr($code, $_[0] - 4, 4)) };
    my ($growth, $exhausted, $open);
    my $i = 0;
    my (%frames, $outgoing, $zero);
    while ($code =~ /\x49\x89\xe3\xb8(.{4})\x49\x29\xc3/sg) {
        my $pc = $-[0];
        my $charge = unpack('V', $1);
        $expect->($pc+11, '0f821e0000004d39eb0f83');
        $expect->($pc+26, '488d0505000000e9');
        $expect->($pc+38, '4885c00f85');
        my $ready = $target->($pc+26);
        my $grow = $target->($pc+38);
        die "guard branch mismatch" unless $ready == $target->($pc+47) && $grow == ($growth //= $grow);
        $expect->($grow, '49894424384d899424e0000000');
        if ($ready == $pc+69) {
            # Ordinary guards also cover outgoing argument areas.
            if (substr($code, $ready, 4) eq "\x55\x48\x89\xe5") {
                $frames{$ready} = 1;
                die "frame charge below saved BP plus return" if $charge < 16;
                if ($charge == 16) {
                    $zero++;
                } else {
                    $expect->($ready+4, 'b8'.unpack('H*', pack('V',$charge-16)).'4829c4');
                }
            } else {
                # Seven scalar arguments in files.vva. Decode the padding,
                # stacked word, register setup, call and exact restoration.
                # The first argument is a local: it comes from rbx or, when it
                # has no register across memory accesses, from its frame slot.
                die "outgoing charge" unless $charge == 24;
                $expect->($ready, 'b8080000004829c4b80600000050');
                my $first = substr($code, $ready+14, 3) eq "\x48\x8b\x7d" ? 4 : 3;
                $expect->($ready+14, '4889df') if $first == 3;
                die "first argument outside the frame" if $first == 4 && unpack('c', substr($code, $ready+17, 1)) >= 0;
                $expect->($ready+14+$first, 'be01000000ba02000000b90300000041b80400000041b905000000e8');
                $expect->($ready+46+$first, '41bb100000004c01dc');
                $outgoing++;
            }
            next;
        }
        die "unexpected helper guard" if $i >= @names || $ready != $pc+52;
        $expect->($pc+47, 'e9');
        my $trap = $target->($ready);
        die "different failure labels" unless $trap == ($exhausted //= $trap);
        $expect->($trap, '4d8b7424204d8b7c2428b808000000');
        my $n = $frames[$i];
        if (defined $n) {
            die "$names[$i] charge" unless $charge == $n+16;
            $frames{$ready} = 1;
            $expect->($ready, '554889e5'.($n ? 'b8'.unpack('H*', pack('V',$n)).'4829c4' : ''));
        } else {
            die "wrapper charge" unless $charge == 8;
            $expect->($ready, 'e8');
            my $callee = $target->($ready+5);
            die "different open_beneath" unless $callee == ($open //= $callee);
        }
        printf "%s %#x %d\n", $names[$i], $base+$pc, $charge;
        $i++;
    }
    die "missing zero-frame control" unless $zero;
    die "missing outgoing control" unless $outgoing;
    die "missing helpers" if $i != @names;
    while ($code =~ /\x55\x48\x89\xe5/g) {
        die "unprotected frame at $-[0]" unless $frames{$-[0]};
    }
}
