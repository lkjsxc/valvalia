// Included at the end of avt's engine module in the temporary test tree.
// This gives the oracle read access to the saved cursors, pen, tabs and modes.
use core::fmt::Write as _;

fn style(s: &mut String, pen: &Pen) {
    let intensity = u8::from(pen.is_bold()) + 2 * u8::from(pen.is_faint());
    let attrs = u8::from(pen.is_italic())
        + 2 * u8::from(pen.is_underline())
        + 4 * u8::from(pen.is_strikethrough())
        + 8 * u8::from(pen.is_blink())
        + 16 * u8::from(pen.is_inverse());
    write!(
        s,
        "[{:?} {:?} {intensity} {attrs}]",
        pen.foreground(),
        pen.background()
    )
    .unwrap();
}

impl crate::Terminal {
    pub fn snapshot(&self) -> String {
        let e = &self.engine;
        let c = self.cursor();
        let alternate = self.active_screen_kind() == ScreenKind::Alternate;
        let mut s = String::new();
        writeln!(
            s,
            "{} {} {} {} {} {} {} {}",
            e.cols,
            e.rows,
            u8::from(alternate),
            c.visible,
            self.cursor_key_app_mode(),
            self.bracketed_paste_mode(),
            e.insert_mode,
            e.new_line_mode
        )
        .unwrap();
        write!(
            s,
            "{} {} {} {} ",
            c.col, c.row, e.origin_mode, e.auto_wrap_mode
        )
        .unwrap();
        style(&mut s, &e.pen);
        s.push('\n');
        for saved in [e.primary_saved_cursor, e.alternate_saved_cursor] {
            if let Some(p) = saved {
                write!(
                    s,
                    "{} {} {} {} ",
                    p.cursor_col, p.cursor_row, p.origin_mode, p.auto_wrap_mode
                )
                .unwrap();
                style(&mut s, &p.pen);
                s.push('\n');
            } else {
                s.push_str("-\n");
            }
        }
        write!(
            s,
            "{} {} {} {} {}",
            e.top_margin,
            e.bottom_margin,
            e.active_charset,
            e.charsets[0] == Charset::Drawing,
            e.charsets[1] == Charset::Drawing
        )
        .unwrap();
        for x in &e.tabs {
            write!(s, " {x}").unwrap();
        }
        s.push('\n');
        if alternate {
            writeln!(s, "{} {}", e.primary_cursor.0, e.primary_cursor.1).unwrap();
        }
        for screen in [
            Some(self.primary_screen()),
            alternate.then(|| self.screen()),
        ]
        .into_iter()
        .flatten()
        {
            writeln!(
                s,
                "history {}",
                screen.all_rows().count() - screen.visible_rows().len()
            )
            .unwrap();
            for row in screen.all_rows() {
                s.push(if row.wraps_to_next() { '+' } else { '|' });
                let mut pen = Pen::default();
                for cell in row.cells() {
                    if *cell.pen() != pen {
                        pen = *cell.pen();
                        style(&mut s, &pen);
                    }
                    s.push(match cell.width() {
                        0 => '<',
                        1 => '.',
                        2 => '>',
                        _ => unreachable!(),
                    });
                    s.push(cell.char());
                }
                s.push('\n');
            }
        }
        s.push_str(".\n");
        s
    }
}
