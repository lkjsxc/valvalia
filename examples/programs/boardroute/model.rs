use std::io::{self, BufRead};
type Answer<T> = Result<T, &'static str>;

fn num(s: &str) -> Answer<usize> {
    if s.len() > 4 || !s.bytes().all(|c| c.is_ascii_digit()) {return Err("number")}
    s.parse().map_err(|_| "number")
}

struct Board { w: usize, h: usize, walls: Vec<bool> }
impl Board {
    fn read(a: &str, b: &str) -> Answer<Self> {
        let mut rows = vec![];
        let mut heights = vec![];
        for layer in [a,b] {
            let before = rows.len();
            if layer != "~" {
                for s in layer.split('/') {
                    if rows.len()-before >= 16 || s.len()>16 { return Err("size") }
                    let s = if s=="-" {""} else {s};
                    if s.contains(|c| c!='.' && c!='#') {return Err("tile")}
                    rows.push(s);
                }
            }
            heights.push(rows.len()-before);
        }
        let h=heights[0];
        if h==0 || h!=heights[1] {return Err("height")}
        let w=rows.iter().map(|s| s.len()).max().unwrap();
        if w==0 {return Err("width")}
        if w*h>64 {return Err("size")}
        let mut walls=vec![false;w*h*2];
        for (i,s) in rows.iter().enumerate() {
            for (j,b) in s.bytes().enumerate() {walls[i*w+j]=b==b'#'}
        }
        Ok(Self{w,h,walls})
    }
    fn draw(&self) -> String {
        let mut s=format!("{}x{}",self.w,self.h);
        for (i,row) in self.walls.chunks(self.w).enumerate() {
            s.push(if i%self.h==0 {' '} else {'/'});
            for &c in row {s.push(if c {'#'} else {'.'})}
        }
        s
    }
}
fn run(line:&str) -> Answer<String> {
    if line.len()>4096 {return Err("length")}
    let f:Vec<_>=line.split_ascii_whitespace().collect();
    if f.len()<3 {return Err("syntax")}
    let b=Board::read(f[1],f[2])?;
    if f[0]=="board" && f.len()==3 {return Ok(b.draw())}
    if f[0]=="cell" && f.len()==6 {
        let (z,y,x)=(num(f[3])?,num(f[4])?,num(f[5])?);
        if z>=2||y>=b.h||x>=b.w {return Err("outside")}
        let i=(z*b.h+y)*b.w+x;
        return Ok(format!("{} {}",i,if b.walls[i] {"#"}else{"."}))
    }
    Err("syntax")
}
fn main() {
    for line in io::stdin().lock().lines() {
        println!("{}",run(&line.unwrap()).unwrap_or_else(|e|format!("error {e}")));
    }
}
