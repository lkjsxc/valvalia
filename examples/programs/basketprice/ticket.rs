//! Only the owner issues and discharges tickets. Every normal exit must
//! transfer or settle all of them, including exits at the end of the script.
pub struct Ticket {
    id: usize,
}

impl Ticket {
    pub fn issue(id: usize) -> Self {
        Self { id }
    }

    pub fn number(&self) -> usize {
        self.id
    }

    pub fn settle(self) -> usize {
        let Ticket { id } = self;
        id
    }
}
