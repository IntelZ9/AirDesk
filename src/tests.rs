use crate::gestures::{
    Action::{self, *},
    Gestures,
};
use crate::tracking::{
    facing, Hand,
    Pose::{self, *},
};

fn hand(pose: Pose, x: f64, y: f64) -> Hand {
    Hand {
        pose,
        x,
        y,
        gap: if pose == Pinch { 0.2 } else { 0.8 },
        side: 1,
    }
}
fn step(g: &mut Gestures, t: f64, h: &[Hand]) -> Action {
    g.step(h, t, 1, true, 1., 1., 0.16).1
}
fn armed() -> Gestures {
    let mut g = Gestures::default();
    let point = hand(Point, 0.3, 0.5);
    assert_eq!(step(&mut g, 1., &[point]), Idle);
    assert_eq!(step(&mut g, 1.14, &[point]), Idle);
    assert!(g.pointer.armed);
    g
}
#[test]
fn short_pinch_clicks_once() {
    let mut g = armed();
    assert_eq!(step(&mut g, 1.2, &[hand(Pinch, 0.3, 0.5)]), Idle);
    assert_eq!(step(&mut g, 1.3, &[hand(Rest, 0.3, 0.5)]), Click);
    assert_eq!(step(&mut g, 1.4, &[]), Idle);
}
#[test]
fn drag_releases_on_dropout() {
    let mut g = armed();
    let pinch = hand(Pinch, 0.3, 0.5);
    for t in [1.2, 1.4] {
        assert_eq!(step(&mut g, t, &[pinch]), Idle)
    }
    assert_eq!(step(&mut g, 1.6, &[pinch]), Down);
    assert!(matches!(
        step(&mut g, 1.65, &[hand(Pinch, 0.4, 0.5)]),
        Cursor(..)
    ));
    assert_eq!(step(&mut g, 1.7, &[]), Up);
    assert_eq!(step(&mut g, 1.8, &[]), Idle);
}
#[test]
fn scroll_needs_consistent_samples() {
    let mut g = Gestures::default();
    for (i, (y, expected)) in [
        (0.5, Idle),
        (0.4, Idle),
        (0.4, Wheel(120)),
        (0.6, Idle),
        (0.6, Wheel(-120)),
    ]
    .into_iter()
    .enumerate()
    {
        assert_eq!(
            step(&mut g, 2. + i as f64 * 0.05, &[hand(Two, 0.3, y)]),
            expected
        );
    }
}
#[test]
fn swipe_locks_until_hand_lowers() {
    let mut g = Gestures::default();
    for (i, x) in [0.2, 0.3, 0.4, 0.5, 0.6, 0.7, 0.8].into_iter().enumerate() {
        assert_eq!(
            step(&mut g, 1. + i as f64 * 0.15, &[hand(Palm, x, 0.5)]),
            if i == 2 { Move(1) } else { Idle }
        );
    }
}
#[test]
fn resize_preserves_anchor_across_dropout() {
    let mut g = Gestures::default();
    let a = hand(Pinch, 0.25, 0.5);
    let mut label = |t, h: &[Hand]| g.step(h, t, 1, true, 1., 1., 0.16).0;
    assert_eq!(label(1., &[a, hand(Pinch, 0.5, 0.5)]), "Resize   /   100%");
    assert_eq!(label(1.05, &[]), "Resize paused");
    assert_eq!(
        label(1.1, &[a, hand(Pinch, 0.75, 0.5)]),
        "Resize   /   150%"
    );
}
#[test]
fn facing_tolerates_small_motion_only_after_acquisition() {
    let mut p = [[0., 0.], [100., 0.], [50., 25.], [50., 50.]];
    assert!(facing(&p, false));
    p[2][0] = 69.;
    assert!(!facing(&p, false));
    assert!(facing(&p, true));
    p[1][0] = 20.;
    assert!(!facing(&p, true));
}
