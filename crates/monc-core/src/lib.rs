//! Deterministic monC semantic foundation.
//!
//! This crate preserves the established v1 root catalogue and Anchor
//! decisions. It does not execute system operations or authorize capabilities.

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub struct Root {
    pub letter: char,
    pub name: &'static str,
    pub meaning: &'static str,
}

pub const ROOTS: [Root; 26] = [
    Root {
        letter: 'A',
        name: "Anchor",
        meaning: "sudo/debug/full authority marker; always subject to policy",
    },
    Root {
        letter: 'B',
        name: "Beer",
        meaning: "follow the current Point",
    },
    Root {
        letter: 'C',
        name: "Caps",
        meaning: "compile or encapsulate",
    },
    Root {
        letter: 'D',
        name: "Don",
        meaning: "anchor for a chain-command",
    },
    Root {
        letter: 'E',
        name: "Evals",
        meaning: "create a summary/evaluation record",
    },
    Root {
        letter: 'F',
        name: "Floor",
        meaning: "activate/request system resources",
    },
    Root {
        letter: 'G',
        name: "Grow",
        meaning: "move to the Caps terminal",
    },
    Root {
        letter: 'H',
        name: "Honcho",
        meaning: "revise/encapsulate a mon into 9; ending provisional",
    },
    Root {
        letter: 'I',
        name: "Inca",
        meaning: "open architecture",
    },
    Root {
        letter: 'J',
        name: "Joint",
        meaning: "system information segment",
    },
    Root {
        letter: 'K',
        name: "Ket",
        meaning: "freeze/deprioritize GPU or visual jobs",
    },
    Root {
        letter: 'L',
        name: "Lap",
        meaning: "list internally connected devices / adjust session",
    },
    Root {
        letter: 'M',
        name: "Mark",
        meaning: "save [[...]] as a quick action/flag",
    },
    Root {
        letter: 'N',
        name: "Nap",
        meaning: "schedule or sleep a job",
    },
    Root {
        letter: 'O',
        name: "Oh",
        meaning: "Point-to-explain with a 0–9 value",
    },
    Root {
        letter: 'P',
        name: "Point",
        meaning: "identify context, source, destination, or highlighted string",
    },
    Root {
        letter: 'Q',
        name: "Queue",
        meaning: "schedule Nap after a command/task and echo callback",
    },
    Root {
        letter: 'R',
        name: "Rinse",
        meaning: "remove tasks for a purpose-command / clean commands",
    },
    Root {
        letter: 'S',
        name: "Sort",
        meaning: "order files and Nap relationships",
    },
    Root {
        letter: 'T',
        name: "To",
        meaning: "assign compile commands to grouped Naps",
    },
    Root {
        letter: 'U',
        name: "Usb",
        meaning: "save state/log to USB after shutdown",
    },
    Root {
        letter: 'V',
        name: "Von",
        meaning: "end multiple Points in a log / verbose output",
    },
    Root {
        letter: 'W',
        name: "Word",
        meaning: "cross-scan Point with Joint/Evals/Queue structure",
    },
    Root {
        letter: 'X',
        name: "Xpt",
        meaning: "start experience log / connect network",
    },
    Root {
        letter: 'Y',
        name: "York",
        meaning: "remove unnecessary steps / Caps to Nap",
    },
    Root {
        letter: 'Z',
        name: "Zap",
        meaning: "save to USB session",
    },
];

pub fn root_by_name(name: &str) -> Option<&'static Root> {
    ROOTS
        .iter()
        .find(|root| root.name.eq_ignore_ascii_case(name))
}

pub fn root_by_letter(letter: char) -> Option<&'static Root> {
    ROOTS
        .iter()
        .find(|root| root.letter == letter.to_ascii_uppercase())
}

/// Return root names matching a prefix, in canonical A-Z order.
pub fn complete_roots(prefix: &str, limit: usize) -> Vec<&'static str> {
    let prefix = prefix.to_ascii_lowercase();

    ROOTS
        .iter()
        .filter(|root| root.name.to_ascii_lowercase().starts_with(&prefix))
        .take(limit)
        .map(|root| root.name)
        .collect()
}

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum AnchorDecision {
    Reject,
    Reflect,
    Validate,
}

impl AnchorDecision {
    /// Only the three established v1 Anchor forms are accepted.
    pub fn parse(source: &str) -> Result<Self, MonCError> {
        match source.trim() {
            "<0" => Ok(Self::Reject),
            "=5" => Ok(Self::Reflect),
            ">1" => Ok(Self::Validate),
            _ => Err(MonCError::UnsupportedAnchor),
        }
    }
}

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum EvaluationStatus {
    Rejected,
    Held,
    Validated,
}

#[derive(Debug, Clone, PartialEq, Eq)]
pub struct Evaluation {
    pub status: EvaluationStatus,
    pub reason: &'static str,
    /// Explicitly false: this core never authorizes or dispatches operations.
    pub authorized: bool,
}

pub fn evaluate(decision: AnchorDecision) -> Evaluation {
    let (status, reason) = match decision {
        AnchorDecision::Reject => (
            EvaluationStatus::Rejected,
            "Anchor rejected; no operation proceeds",
        ),
        AnchorDecision::Reflect => (
            EvaluationStatus::Held,
            "Anchor requests reflection; more evidence is required",
        ),
        AnchorDecision::Validate => (
            EvaluationStatus::Validated,
            "Structure validated; capability authorization is separate",
        ),
    };

    Evaluation {
        status,
        reason,
        authorized: false,
    }
}

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum MonCError {
    UnsupportedAnchor,
}

/// Version of the implemented host-side C ABI.
#[no_mangle]
pub extern "C" fn monc_abi_version() -> u32 {
    1
}

/// C-compatible result structure.
#[repr(C)]
#[derive(Debug, Clone, Copy)]
pub struct MoncAbiResult {
    pub abi_version: u32,
    pub status: u32,
    pub authorized: u32,
}

/// Evaluate one established Anchor decision through the C ABI.
///
/// Return codes:
/// 0 = success
/// 1 = invalid argument
/// 2 = unsupported input
///
/// # Safety
/// Non-null input must point to `input_len` readable bytes.
/// Non-null output must point to a writable `MoncAbiResult`.
#[no_mangle]
pub unsafe extern "C" fn monc_evaluate_anchor_v1(
    input: *const u8,
    input_len: usize,
    output: *mut MoncAbiResult,
) -> i32 {
    if output.is_null() || input_len > 16 {
        return 1;
    }

    let bytes = if input_len == 0 {
        &[]
    } else {
        if input.is_null() {
            return 1;
        }

        unsafe { std::slice::from_raw_parts(input, input_len) }
    };

    let source = match std::str::from_utf8(bytes) {
        Ok(value) => value,
        Err(_) => return 2,
    };

    let decision = match AnchorDecision::parse(source) {
        Ok(value) => value,
        Err(_) => return 2,
    };

    let evaluation = evaluate(decision);

    let status = match evaluation.status {
        EvaluationStatus::Rejected => 0,
        EvaluationStatus::Held => 1,
        EvaluationStatus::Validated => 2,
    };

    let result = MoncAbiResult {
        abi_version: 1,
        status,
        authorized: 0,
    };

    unsafe {
        output.write(result);
    }

    0
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn catalogue_contains_all_26_roots() {
        assert_eq!(ROOTS.len(), 26);
        assert_eq!(ROOTS[0].name, "Anchor");
        assert_eq!(ROOTS[25].name, "Zap");
    }

    #[test]
    fn catalogue_preserves_all_v1_root_names() {
        let expected = [
            "Anchor", "Beer", "Caps", "Don", "Evals", "Floor", "Grow", "Honcho", "Inca", "Joint",
            "Ket", "Lap", "Mark", "Nap", "Oh", "Point", "Queue", "Rinse", "Sort", "To", "Usb",
            "Von", "Word", "Xpt", "York", "Zap",
        ];

        for (root, name) in ROOTS.iter().zip(expected.iter()) {
            assert_eq!(root.name, *name);
        }
    }

    #[test]
    fn shared_v1_anchor_fixture_matches_rust_engine() {
        let fixture = include_str!("../../../tests/fixtures/monc_anchor_v1.tsv");

        for line in fixture.lines() {
            let mut fields = line.split('\t');
            let expression = fields.next().unwrap();
            let expected = fields.next().unwrap();

            let decision = AnchorDecision::parse(expression).unwrap();
            let actual = evaluate(decision);

            let actual_status = match actual.status {
                EvaluationStatus::Rejected => "rejected",
                EvaluationStatus::Held => "held",
                EvaluationStatus::Validated => "validated",
            };

            assert_eq!(actual_status, expected);
            assert!(!actual.authorized);
        }
    }

    #[test]
    fn root_lookup_is_case_insensitive() {
        assert_eq!(root_by_name("point").unwrap().letter, 'P');
        assert_eq!(root_by_letter('z').unwrap().name, "Zap");
    }

    #[test]
    fn completion_returns_prefix_matches() {
        assert_eq!(complete_roots("Po", 10), vec!["Point"]);
        assert_eq!(complete_roots("", 3).len(), 3);
        assert!(complete_roots("unknown", 10).is_empty());
    }

    #[test]
    fn established_anchor_decisions_are_recognized() {
        assert_eq!(AnchorDecision::parse("<0"), Ok(AnchorDecision::Reject));
        assert_eq!(AnchorDecision::parse("=5"), Ok(AnchorDecision::Reflect));
        assert_eq!(AnchorDecision::parse(">1"), Ok(AnchorDecision::Validate));
    }

    #[test]
    fn unsupported_anchor_forms_fail_closed() {
        assert_eq!(
            AnchorDecision::parse(">9"),
            Err(MonCError::UnsupportedAnchor)
        );
        assert_eq!(
            AnchorDecision::parse("anything"),
            Err(MonCError::UnsupportedAnchor)
        );
    }

    #[test]
    fn validation_never_grants_authorization() {
        let result = evaluate(AnchorDecision::Validate);
        assert_eq!(result.status, EvaluationStatus::Validated);
        assert!(!result.authorized);
    }

    #[test]
    fn reflection_holds() {
        assert_eq!(
            evaluate(AnchorDecision::Reflect).status,
            EvaluationStatus::Held
        );
    }

    #[test]
    fn rejection_stops_progress() {
        assert_eq!(
            evaluate(AnchorDecision::Reject).status,
            EvaluationStatus::Rejected
        );
    }
}
