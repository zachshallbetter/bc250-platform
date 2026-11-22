#![forbid(unsafe_code)]
//! Shared headless BC-250 scene types. No I/O, GUI toolkit, or privileged hardware.

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum EvidenceOrigin {
    SyntheticModel,
    ExternalSource,
    PhysicalObservation,
    DerivedAnalysis,
}

impl EvidenceOrigin {
    pub const fn as_str(self) -> &'static str {
        match self {
            Self::SyntheticModel => "synthetic_model",
            Self::ExternalSource => "external_source",
            Self::PhysicalObservation => "physical_observation",
            Self::DerivedAnalysis => "derived_analysis",
        }
    }
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Verification {
    Unverified,
    Reproduced,
    IndependentlyVerified,
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Availability {
    NotAssessed,
    Supported,
    Blocked,
    Unsupported,
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum RiskLevel {
    L0,
    L1,
    L2,
    L3,
}

/// A source classification, never an approval or ability to execute on hardware.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub struct Classification {
    pub origin: EvidenceOrigin,
    pub verification: Verification,
    pub availability: Availability,
    pub risk_level: RiskLevel,
}

impl Classification {
    pub const fn synthetic() -> Self {
        Self {
            origin: EvidenceOrigin::SyntheticModel,
            verification: Verification::Unverified,
            availability: Availability::NotAssessed,
            risk_level: RiskLevel::L0,
        }
    }
}

/// Stable identities are independent of the eventual renderer or egui widget tree.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Tile {
    Games,
    Media,
    System,
}

impl Tile {
    pub const fn id(self) -> &'static str {
        match self {
            Self::Games => "home.games",
            Self::Media => "home.media",
            Self::System => "home.system",
        }
    }

    const fn next(self) -> Self {
        match self {
            Self::Games => Self::Media,
            Self::Media => Self::System,
            Self::System => Self::Games,
        }
    }

    const fn previous(self) -> Self {
        match self {
            Self::Games => Self::System,
            Self::Media => Self::Games,
            Self::System => Self::Media,
        }
    }
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum SemanticAction {
    NavigateRight,
    NavigateLeft,
    Confirm,
    Back,
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub struct SceneEvent {
    pub sequence: u64,
    pub focus_id: &'static str,
    pub action: SemanticAction,
    pub selected: Tile,
    pub opened: Option<Tile>,
    pub origin: EvidenceOrigin,
}

#[derive(Clone, Debug, PartialEq, Eq)]
pub struct SceneState {
    focus: Tile,
    opened: Option<Tile>,
    sequence: u64,
}

impl Default for SceneState {
    fn default() -> Self {
        Self {
            focus: Tile::Games,
            opened: None,
            sequence: 0,
        }
    }
}

impl SceneState {
    pub fn focus(&self) -> Tile {
        self.focus
    }

    pub fn opened(&self) -> Option<Tile> {
        self.opened
    }

    /// Deterministic semantic action dispatch, shared by headless and UI presentation.
    pub fn dispatch(&mut self, action: SemanticAction) -> SceneEvent {
        match action {
            SemanticAction::NavigateRight if self.opened.is_none() => {
                self.focus = self.focus.next();
            }
            SemanticAction::NavigateLeft if self.opened.is_none() => {
                self.focus = self.focus.previous();
            }
            SemanticAction::Confirm => {
                self.opened = Some(self.focus);
            }
            SemanticAction::Back => {
                self.opened = None;
            }
            _ => {}
        }
        self.sequence += 1;
        SceneEvent {
            sequence: self.sequence,
            focus_id: self.focus.id(),
            action,
            selected: self.focus,
            opened: self.opened,
            origin: EvidenceOrigin::SyntheticModel,
        }
    }

    pub fn replay(actions: &[SemanticAction]) -> Vec<SceneEvent> {
        let mut scene = Self::default();
        actions.iter().map(|action| scene.dispatch(*action)).collect()
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn semantic_focus_is_deterministic_across_presentations() {
        let actions = [
            SemanticAction::NavigateRight,
            SemanticAction::Confirm,
            SemanticAction::NavigateRight,
            SemanticAction::Back,
            SemanticAction::NavigateLeft,
        ];
        let first = SceneState::replay(&actions);
        let second = SceneState::replay(&actions);
        assert_eq!(first, second);
        assert_eq!(first[0].focus_id, "home.media");
        assert_eq!(first[1].opened, Some(Tile::Media));
        // Focus cannot be changed under the opened modal.
        assert_eq!(first[2].focus_id, "home.media");
        assert_eq!(first[4].focus_id, "home.games");
    }

    #[test]
    fn evidence_origin_cannot_be_promoted_by_ui_state() {
        let mut scene = SceneState::default();
        let event = scene.dispatch(SemanticAction::Confirm);
        assert_eq!(event.origin, EvidenceOrigin::SyntheticModel);
        assert_eq!(Classification::synthetic().verification, Verification::Unverified);
    }
}
