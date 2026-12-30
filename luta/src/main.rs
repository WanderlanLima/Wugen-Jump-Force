// Um lutador por processo: carrega e luta 60 s, computador contra computador (KFM).
use rugen_sim::{Buttons, headless::*};
use std::{path::PathBuf, time::Instant};
fn main() {
    let a: Vec<String> = std::env::args().collect();
    let mut p = PathBuf::from(&a[1]);
    if p.extension().is_some_and(|e| e == "rgc") {
        match rugen_formats::vfs::archive(&p).and_then(|a| a.meta()) {
            Ok(m) => p.push(m.def),
            Err(e) => { println!("FALHA_CARREGAR {e}"); return; }
        }
    }
    let r = PathBuf::from(std::env::var("MOTOR").unwrap_or_else(|_| "motor".into()));
    let human = std::env::var("MAOS").is_ok();
    let kfm = r.join("reference/mugen-1.1b1/chars/kfm/kfm.def");
    let data = r.join("dist/pkgdata");
    let motif = r.join("reference/mugen-1.1b1/data/system.def");
    let spec = MatchSpec { p1: &p, p2: &kfm, stage: None, data_dir: &data, motif: &motif, zoom: (1.0, 1.0),
        movement: Default::default(), round_time: Some(-1), ai: [if human { 0 } else { 8 }, 8], fighter_size: if std::env::var("SZ").is_ok() { rugen_sim::scale::FighterSize::None } else { Default::default() }, seed: std::env::var("SEED").ok().and_then(|v| v.parse().ok()).unwrap_or(1), life: Some(1000) };
    let mut hands = Hands { on: human, seed: spec.seed as u32 | 1, now: 0, left: 0 };
    let t0 = Instant::now();
    let mut w = match build_world(&spec) { Ok(w) => w, Err(e) => { println!("FALHA_CARREGAR {e}"); return; } };
    let load = t0.elapsed().as_secs_f32();
    w.combat.more_ctrls = true; w.combat.root_power = true;
    let warn = w.data[0].warnings.clone();
    let mut bad = Vec::new();
    let mut intro = 0u32;
    while w.round.round_state() != 2 && intro < 60 * 60 {
        let b = if intro % 30 < 2 { Buttons::from_bits(1 << 4) } else { Buttons::from_bits(0) };
        w.step(&[b, Buttons::from_bits(0)]); intro += 1; if std::env::var("TR").is_ok() && intro % 400 == 0 { for q in &w.players { eprintln!("i{intro} rs{} st{} time{} pos{:?} ctrl{}", w.round.round_state(), q.state_no, q.state_time, q.pos, q.ctrl); } }
    }
    if w.round.round_state() != 2 { bad.push("PRESO_NA_INTRO".to_string()); }
    let (mut t, mut worst, mut slow, mut dealt, mut taken) = (0u32, 0f32, 0u32, 0i32, 0i32);
    let mut most = 0; let mut missing = std::collections::BTreeSet::new();
    let mut seen = std::collections::BTreeSet::new(); let (mut same, mut longest) = ((0, 0u32), (0, 0u32));
    let f0 = Instant::now();
    while bad.is_empty() && w.round.round_state() == 2 && t < 60 * 60 {
        let l = [w.players[0].life, w.players[1].life];
        let s0 = Instant::now(); let b = hands.next(); if human { w.step(&[Buttons::from_bits(b), Buttons::from_bits(0)]) } else { w.step(&[]) }; let ms = s0.elapsed().as_secs_f32() * 1e3;
        worst = worst.max(ms); slow += u32::from(ms > 16.0); t += 1;
        dealt += (l[1] - w.players[1].life).max(0); taken += (l[0] - w.players[0].life).max(0);
        most = most.max(w.players.iter().filter(|p| !p.removed).count());
        let q = &w.players[0]; let own = q.state_no; seen.insert(own);
        if !q.pos.iter().chain(q.vel.iter()).all(|v| v.is_finite()) { bad.push("POSICAO_INVALIDA".into()); }
        if !w.data[0].states.contains_key(&own) && !w.data[1].states.contains_key(&own) { missing.insert(own); }
        if same.0 == own { same.1 += 1 } else { same = (own, 1) }
        if same.1 > longest.1 { longest = same }
        if std::env::var("TR").is_ok() && (same.1 <= std::env::var("TQ").ok().and_then(|v| v.parse().ok()).unwrap_or(1) || same.1 % 400 == 0) { let e=&w.players[1]; eprintln!("t{t} st{own} time{} pos{:?} vel{:?} anim{:?} ctrl{} hp{} | P2 st{} life{} pos{:?}", q.state_time, q.pos, q.vel, q.anim, q.ctrl, q.hit_pause_time, e.state_no, e.life, e.pos); }
    }
    if bad.is_empty() && dealt == 0 { bad.push("NAO_CAUSOU_DANO".into()); }
    if longest.1 > 1200 { bad.push(format!("PARADO_NO_ESTADO_{}_{}s", longest.0, longest.1 / 60)); }
    if !missing.is_empty() { bad.push(format!("ESTADO_INEXISTENTE {missing:?}")); }
    if slow > t / 20 { bad.push("LENTO".into()); }
    let rss = std::fs::read_to_string("/proc/self/status").unwrap_or_default().lines().find(|l| l.starts_with("VmHWM")).map(|l| l[6..].trim().to_string());
    println!("{} | carga {load:.1}s | intro {}s | luta {}s em {:.1}s | dano {dealt}/{taken} | estados {} | pior quadro {worst:.1}ms lentos {slow} | objetos {most} | avisos {} | mem {:?}",
        if bad.is_empty() { "OK".into() } else { bad.join(", ") }, intro / 60, t / 60, f0.elapsed().as_secs_f32(), seen.len(), warn.len(), rss);
    for x in warn { eprintln!("aviso: {x}"); }
}

/// Someone at the buttons: holds a direction and presses at random, a while each.
struct Hands { on: bool, seed: u32, now: u16, left: u32 }
impl Hands {
    fn roll(&mut self, n: u32) -> u32 {
        self.seed ^= self.seed << 13; self.seed ^= self.seed >> 17; self.seed ^= self.seed << 5;
        self.seed % n
    }
    fn next(&mut self) -> u16 {
        if !self.on { return 0; }
        if self.left == 0 {
            self.left = 3 + self.roll(22);
            let dir = [0, 0, 1, 2, 4, 4, 8, 8, 8, 8, 6, 10][self.roll(12) as usize];
            let press = if self.roll(5) < 3 { 1 << (4 + self.roll(7)) } else { 0 };
            self.now = dir | press;
        }
        self.left -= 1;
        self.now
    }
}
