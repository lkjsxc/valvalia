#!/usr/bin/perl
# Shared by the native gate and the Rust witness. Keep locations out of
# the digest so an edit inside a body doesn't invalidate the headers.
use strict;
use warnings;
use Digest::SHA qw(sha256_hex);
use File::Find;

my $mode = shift // '--check';
die "usage: $0 [--headers|--digest|--check]\n"
    unless $mode =~ /^--(headers|check|digest)$/ && !@ARGV;

sub read_file {
    open my $in, '<', $_[0] or die "$_[0]: $!\n";
    local $/;
    return scalar <$in>;
}

my (@files, @manifest);
find(sub { push @files, $File::Find::name if /\.vva$/ }, 'library');
die "no library files\n" unless @files;
for my $path (sort @files) {
    my $text = read_file($path);
    my @headers;
    # Blank literals and comments, preserving source lines. A single quote
    # starts a lifetime unless it encloses a character.
    $text =~ s{
        //[^\n]* | (/\* (?: [^*/]++ | /(?!\*) | \*(?!/) | (?1) )* \*/)
      | \b b?r(\#+)".*?"\2
      | "(?:[^"\\]++|\\.)*+"
      | '(?:\\(?:x\w\w|u\{[^\}]+\}|.)|[^'\\])'
    }{my $s = $&; ' ' . ("\n" x ($s =~ tr/\n//)) . ' '}gesx;
    my ($pos, $line) = (0, 1);
    while ($text =~ /\bimpl\b|\#\s*\[\s*derive\b/g) {
        my ($kind, $at) = ($&, $-[0]);
        $line += substr($text, $pos, $at - $pos) =~ tr/\n//;
        $pos = $at;
        my $header;
        if ($kind eq 'impl') {
            $text =~ /\G\s*([^{}]+?)\s*\{/gc or die "$path:$line: incomplete impl\n";
            $header = $1;
            next unless $header =~ /\bfor\b/;
        } else {
            $text =~ /\G\s*\(([^()]*)\)\s*\]\s*(?:pub(?:\s*\(\w+\))?\s+)?(?:struct|enum)\s+(\w+(?:\s*<[^{};]+?>)?)(?=\s*[{(;])/gc
                or die "$path:$line: unrecognized derive\n";
            ($kind, $header) = ('derive', "$1 for $2");
        }
        $header =~ s/\s+/ /g;
        push @headers, "$kind\t$header\n";
        print "$path\t$line\t$headers[-1]" if $mode eq '--headers';
    }
    push @manifest, join("\t", $path, scalar @headers, sha256_hex(join('', sort @headers))) . "\n" if @headers;
}
die "empty library header table\n" unless @manifest;
# Pin the exact negative evidence alongside the positive implementation headers.
my $source = 'src/elaborate/where_predicates.vva';
my ($table) = read_file($source) =~ /^(fn absent_shared\(.*?^\})/ms;
die "missing shared reference evidence\n" unless defined $table;
my $rows = () = $table =~ m{// rustc }g;
die "empty shared reference evidence\n" unless $rows;
push @manifest, join("\t", $source, $rows, sha256_hex($table)) . "\n";
print @manifest if $mode eq '--digest';
if ($mode eq '--check') {
    die "library impl headers changed. Run python3 -I witness/library-impls.py --update to check them and refresh tools/library-impls.tsv\n"
        unless read_file('tools/library-impls.tsv') eq join('', @manifest);
}
