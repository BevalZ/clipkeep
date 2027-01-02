// One hook thread owns all transitions. The injected replay never enters this machine.
pub const WINDOW_MS: u32 = 350;

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub struct Press {
    pub ticket: u64,
    pub window: usize,
    pub time: u32,
    pub clipboard: u32,
}

#[derive(Default)]
pub struct Chord {
    pending: Option<Press>,
    swallowed: bool,
}

#[derive(Debug, PartialEq, Eq)]
pub enum Effect {
    Pass,
    Swallow,
    Wait,
    Replay(Press),
    Start(Press),
}

impl Chord {
    pub fn down(&mut self, press: Option<Press>) -> Effect {
        if self.swallowed {
            return Effect::Swallow;
        }
        let Some(press) = press else {
            return Effect::Pass;
        };
        self.swallowed = true;
        if let Some(first) = self.pending.replace(press)
            && first.ticket == press.ticket
            && first.window == press.window
            && first.clipboard == press.clipboard
        {
            if press.time.wrapping_sub(first.time) <= WINDOW_MS {
                self.pending = None;
                return Effect::Start(first);
            }
            // A delayed timer must not turn two widely spaced pastes into a combo.
            return Effect::Replay(first);
        }
        Effect::Wait
    }

    pub fn up(&mut self) -> bool {
        std::mem::take(&mut self.swallowed)
    }

    pub fn flush(&mut self) -> Option<Press> {
        self.pending.take()
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn tap(time: u32) -> Press {
        Press {
            ticket: 2,
            window: 1,
            time,
            clipboard: 7,
        }
    }

    #[test]
    fn ordinary_v_passes_and_single_replays_only_once() {
        let mut state = Chord::default();
        assert_eq!(state.down(None), Effect::Pass);
        assert!(!state.up());
        assert_eq!(state.down(Some(tap(0))), Effect::Wait);
        assert!(state.up());
        assert_eq!(state.flush(), Some(tap(0)));
        assert_eq!(state.flush(), None);
        assert_eq!(state.down(Some(tap(120))), Effect::Wait);
    }

    #[test]
    fn second_distinct_press_fires_even_across_tick_wrap() {
        let mut state = Chord::default();
        let first = tap(u32::MAX - 100);
        assert_eq!(state.down(Some(first)), Effect::Wait);
        assert_eq!(state.down(Some(tap(5))), Effect::Swallow);
        assert!(state.up());
        assert_eq!(state.down(Some(tap(100))), Effect::Start(first));
        assert_eq!(state.down(None), Effect::Swallow);
        assert!(state.up());
        assert_eq!(state.flush(), None);
    }

    #[test]
    fn time_and_destination_bound_the_chord() {
        for next in [
            Press {
                window: 2,
                ..tap(1)
            },
            Press {
                ticket: 4,
                ..tap(1)
            },
            Press {
                clipboard: 8,
                ..tap(1)
            },
            tap(WINDOW_MS + 1),
        ] {
            let mut state = Chord::default();
            state.down(Some(tap(0)));
            assert!(state.up());
            assert!(!matches!(state.down(Some(next)), Effect::Start(_)));
            assert_eq!(state.flush(), Some(next));
        }
    }
}
