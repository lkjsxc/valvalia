#!/usr/bin/perl
# Reviewed stack effects in production emitters. Keep this independent of
# profiling kinds and of reachability in a particular linked specimen.
use strict;
use warnings;

sub inventory {
    my ($file, $text) = @_;
    my @rows;
    $text =~ s{//[^\n]*}{}g;
    my $fn = 'module';
    # Parentheses in nested call arguments are balanced before taking a site.
    my $args = qr/(\((?:[^()]++|(?-1))*\))/;
    my $effect = qr/
        \.(?:call|call_register|raw|raw_bytes|relative_entry|append_fragment|
            open_frame|restore_frame|manage_stack|start_stack|push_argument|output|
            pad_arguments|release_arguments|veneer_\w+|system_memory|encode_\w+|memory|word) |
        \b(?:a|self)\.(?:push|pop) |
        \b(?:stack_available|stack_check|prologue|helper_frame|guarded_frame|helper_site) |
        \.bytes\.(?:push|extend\w*|insert|resize|append|splice|truncate) |
        \.(?:rr|lea|mov|address|immediate|load|load_width)(?=\((?:0x\w+,)?(?:SP|BP|\d+)(?:,|\))) |
        \b(?:workers|read_region)::emit |
        \.bind(?=\((?:p\.(?:file_map_readonly|read_region_drop|image_\w+|worker_\w+|file_open|directory_open_directory)|ifreceive\{p\.channel_|label\))) |
        \b(?:kill_wait|byte_io|file_io)
    /x;
    for my $part (split /(?=\bfn\s+\w+\s*(?:<|\())/, $text) {
        $fn = $1 if $part =~ /^fn\s+(\w+)/;
        my $body = $part;
        $body =~ s/\bpub(?:\(\w+\))?\s*$//;
        $part =~ s/\s+//g;
        my @sites;
        while ($part =~ /(?:$effect)$args|(?:VVACODE\d+|velvalia-native-functions-\d+)|\.bytes\[[^;]+?\][-+^|&]?=(?!=)[^;]+;|\b(?:a|self|assembler)\.bytes=(?!=)[^;]+;|&mut\w+\.bytes\b/g) {
            push @sites, $&;
        }
        # Also bind the geometry arguments, branch predicates and order of
        # operations inside the constructors, outgoing areas and veneers.
        if (($file eq 'src/native.vva' && $fn =~ /^(?:invoke|call|stack_check|guarded_frame)$/) ||
            ($file eq 'src/native/platform.vva' && $fn eq 'emit') ||
            ($file eq 'src/x86.vva' && $fn =~ /^(?:output|open_frame|restore_frame|pad_arguments|release_arguments|rr|push|pop)$/) ||
            ($file =~ m{^src/native/uefi/} && $fn =~ /^(?:enter_firmware|timer|setup_segments)$/)) {
            # Keep reviewed instructions readable in diffs. Platform setup
            # is pinned through the entry call, before diagnostics and exit.
            $body =~ s/(a\.call\(entry_label\);).*/$1/s if $file eq 'src/native/platform.vva';
            @sites = grep {length} map {s/^\s+|\s+$//g; $_} split /\n/, $body;
        } elsif ($file eq 'src/native/platform.vva' || $file eq 'src/native/process.vva') {
            # No branch or label may enter after either nested-call check.
            while ($part =~ /super::stack_check\(a,p,8,None\);/g) {
                die "unguarded nested call in $file\n"
                    unless substr($part, pos($part)) =~ /^a\.call\(p\.open_beneath\);/;
            }
        }
        next unless @sites;
        push @rows, "$file $fn\n", map { "  $_\n" } @sites;
    }
    return join('', @rows);
}

sub check_controls {
    my ($file, $source) = @_;
    my @changes = (
        ['src/native.vva', 'a.open_frame(bytes);', 'a.push(BP); a.mov(BP,SP); a.lea(SP,SP,-16);'],
        ['src/native/read_region.vva', 'a.bind(p.file_map_readonly); super::helper_frame(a, p, 208);',
            'super::helper_frame(a, p, 208); a.bind(p.file_map_readonly);'],
        ['src/native/read_region.vva', 'a.store(BP,-16,DI);', 'a.rr(0x29,4,A,true);'],
        ['src/native/read_region.vva', 'a.store(BP,-16,DI);', 'a.raw(&[0x55,0xe8]);'],
        ['src/native/read_region.vva', 'a.store(BP,-16,DI);', 'a.bytes.push(0x55);'],
        ['src/native/units.vva', 'workers::emit(', 'a.raw(&[0x55]); workers::emit('],
        ['src/native/units.vva', 'workers::emit(', 'a.bytes=vec![0x55]; workers::emit('],
        ['src/native/process.vva', 'a.bind(p.directory_open_directory);', 'a.call(p.open_beneath);'],
        ['src/native/process.vva', 'super::stack_check(a, p, 8, None);', ''],
        ['src/native.vva', 'stack_bytes + 8, self.site', 'stack_bytes, self.site'],
        ['src/native/uefi/memory.vva', 'stack_available(a, p, 88, site)', 'stack_available(a, p, 80, site)'],
        ['src/x86.vva', 'self.output(reg);', ''],
        ['src/native/cache.vva', 'VVACODE4', 'VVACODE3'],
    );
    for my $test (@changes) {
        my ($path, $old, $new) = @$test;
        next if $file ne $path;
        my $copy = $source;
        $copy =~ s/\Q$old\E/$new/ or die "stale control in $file: $old\n";
        die "missed stack effect in $file: $new\n" if inventory($file, $source) eq inventory($file, $copy);
    }
}
for my $file (@ARGV) {
    open my $fh, '<', $file or die "$file: $!\n";
    my $source = do {local $/; <$fh>};
    check_controls($file, $source);
    print inventory($file, $source);
}
