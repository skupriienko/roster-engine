#![forbid(unsafe_code)]

use std::collections::{BTreeMap, BTreeSet, HashMap, HashSet};
use std::fmt::Write as _;

/// Minimal zero-dependency JSON value representation.
#[derive(Debug, Clone, PartialEq)]
pub enum JsonValue {
    Null,
    Bool(bool),
    Number(f64),
    Str(String),
    Array(Vec<JsonValue>),
    Object(Vec<(String, JsonValue)>),
}

impl JsonValue {
    pub fn get(&self, key: &str) -> Option<&JsonValue> {
        match self {
            JsonValue::Object(entries) => entries.iter().find(|(k, _)| k == key).map(|(_, v)| v),
            _ => None,
        }
    }

    pub fn as_str(&self) -> Option<&str> {
        match self {
            JsonValue::Str(s) => Some(s.as_str()),
            _ => None,
        }
    }

    pub fn as_f64(&self) -> Option<f64> {
        match self {
            JsonValue::Number(n) => Some(*n),
            _ => None,
        }
    }

    pub fn as_i64(&self) -> Option<i64> {
        match self {
            JsonValue::Number(n) if n.is_finite() => Some(*n as i64),
            _ => None,
        }
    }

    pub fn as_usize(&self) -> Option<usize> {
        match self {
            JsonValue::Number(n) if n.is_finite() && *n >= 0.0 => Some(*n as usize),
            _ => None,
        }
    }

    pub fn as_array(&self) -> Option<&[JsonValue]> {
        match self {
            JsonValue::Array(arr) => Some(arr.as_slice()),
            _ => None,
        }
    }

    pub fn to_json(&self) -> String {
        let mut out = String::new();
        self.write_json(&mut out);
        out
    }

    fn write_json(&self, out: &mut String) {
        match self {
            JsonValue::Null => out.push_str("null"),
            JsonValue::Bool(true) => out.push_str("true"),
            JsonValue::Bool(false) => out.push_str("false"),
            JsonValue::Number(n) => {
                if n.is_finite() {
                    if n.fract() == 0.0 && n.abs() < (i64::MAX as f64) {
                        let _ = write!(out, "{}", *n as i64);
                    } else {
                        let _ = write!(out, "{}", n);
                    }
                } else {
                    out.push_str("null");
                }
            }
            JsonValue::Str(s) => write_escaped_str(s, out),
            JsonValue::Array(arr) => {
                out.push('[');
                for (i, item) in arr.iter().enumerate() {
                    if i > 0 {
                        out.push(',');
                    }
                    item.write_json(out);
                }
                out.push(']');
            }
            JsonValue::Object(entries) => {
                out.push('{');
                for (i, (k, v)) in entries.iter().enumerate() {
                    if i > 0 {
                        out.push(',');
                    }
                    write_escaped_str(k, out);
                    out.push(':');
                    v.write_json(out);
                }
                out.push('}');
            }
        }
    }
}

fn write_escaped_str(s: &str, out: &mut String) {
    out.push('"');
    for ch in s.chars() {
        match ch {
            '"' => out.push_str("\\\""),
            '\\' => out.push_str("\\\\"),
            '\n' => out.push_str("\\n"),
            '\r' => out.push_str("\\r"),
            '\t' => out.push_str("\\t"),
            '\x08' => out.push_str("\\b"),
            '\x0c' => out.push_str("\\f"),
            c if (c as u32) < 0x20 => {
                let _ = write!(out, "\\u{:04x}", c as u32);
            }
            c => out.push(c),
        }
    }
    out.push('"');
}

struct JsonParser<'a> {
    bytes: &'a [u8],
    pos: usize,
}

impl<'a> JsonParser<'a> {
    fn new(input: &'a str) -> Self {
        Self {
            bytes: input.as_bytes(),
            pos: 0,
        }
    }

    fn skip_ws(&mut self) {
        while self.pos < self.bytes.len() && self.bytes[self.pos].is_ascii_whitespace() {
            self.pos += 1;
        }
    }

    fn peek(&self) -> Option<u8> {
        self.bytes.get(self.pos).copied()
    }

    fn parse(&mut self) -> Result<JsonValue, String> {
        self.skip_ws();
        let val = self.parse_value()?;
        self.skip_ws();
        if self.pos != self.bytes.len() {
            return Err(format!("Trailing characters at byte {}", self.pos));
        }
        Ok(val)
    }

    fn parse_value(&mut self) -> Result<JsonValue, String> {
        self.skip_ws();
        match self.peek() {
            Some(b'n') => self.parse_null(),
            Some(b't') | Some(b'f') => self.parse_bool(),
            Some(b'"') => self.parse_string().map(JsonValue::Str),
            Some(b'[') => self.parse_array(),
            Some(b'{') => self.parse_object(),
            Some(b'-') | Some(b'0'..=b'9') => self.parse_number(),
            Some(c) => Err(format!("Unexpected byte '{}' at {}", c as char, self.pos)),
            None => Err("Unexpected end of JSON input".to_string()),
        }
    }

    fn parse_null(&mut self) -> Result<JsonValue, String> {
        if self.bytes[self.pos..].starts_with(b"null") {
            self.pos += 4;
            Ok(JsonValue::Null)
        } else {
            Err(format!("Invalid literal at {}", self.pos))
        }
    }

    fn parse_bool(&mut self) -> Result<JsonValue, String> {
        if self.bytes[self.pos..].starts_with(b"true") {
            self.pos += 4;
            Ok(JsonValue::Bool(true))
        } else if self.bytes[self.pos..].starts_with(b"false") {
            self.pos += 5;
            Ok(JsonValue::Bool(false))
        } else {
            Err(format!("Invalid boolean at {}", self.pos))
        }
    }

    fn parse_string(&mut self) -> Result<String, String> {
        if self.peek() != Some(b'"') {
            return Err(format!("Expected '\"' at {}", self.pos));
        }
        self.pos += 1;
        let mut out = String::new();
        while self.pos < self.bytes.len() {
            let b = self.bytes[self.pos];
            if b == b'"' {
                self.pos += 1;
                return Ok(out);
            }
            if b == b'\\' {
                self.pos += 1;
                let esc = *self
                    .bytes
                    .get(self.pos)
                    .ok_or_else(|| "Unterminated escape".to_string())?;
                self.pos += 1;
                match esc {
                    b'"' => out.push('"'),
                    b'\\' => out.push('\\'),
                    b'/' => out.push('/'),
                    b'b' => out.push('\x08'),
                    b'f' => out.push('\x0c'),
                    b'n' => out.push('\n'),
                    b'r' => out.push('\r'),
                    b't' => out.push('\t'),
                    b'u' => {
                        let code = self.parse_hex4()?;
                        if (0xD800..=0xDBFF).contains(&code) {
                            if self.bytes.get(self.pos..self.pos + 2) == Some(b"\\u") {
                                self.pos += 2;
                                let low = self.parse_hex4()?;
                                if (0xDC00..=0xDFFF).contains(&low) {
                                    let combined =
                                        0x10000 + (((code as u32 - 0xD800) << 10) | (low as u32 - 0xDC00));
                                    if let Some(ch) = char::from_u32(combined) {
                                        out.push(ch);
                                    }
                                }
                            }
                        } else if let Some(ch) = char::from_u32(code as u32) {
                            out.push(ch);
                        }
                    }
                    other => return Err(format!("Invalid escape '\\{}'", other as char)),
                }
            } else {
                let s = std::str::from_utf8(&self.bytes[self.pos..])
                    .map_err(|_| "Invalid UTF-8 in JSON string".to_string())?;
                let ch = s.chars().next().ok_or_else(|| "Empty UTF-8".to_string())?;
                out.push(ch);
                self.pos += ch.len_utf8();
            }
        }
        Err("Unterminated JSON string".to_string())
    }

    fn parse_hex4(&mut self) -> Result<u16, String> {
        let slice = self
            .bytes
            .get(self.pos..self.pos + 4)
            .ok_or_else(|| "Truncated \\uXXXX escape".to_string())?;
        let s = std::str::from_utf8(slice).map_err(|_| "Invalid \\uXXXX".to_string())?;
        let val = u16::from_str_radix(s, 16).map_err(|_| format!("Invalid hex '{}'", s))?;
        self.pos += 4;
        Ok(val)
    }

    fn parse_number(&mut self) -> Result<JsonValue, String> {
        let start = self.pos;
        if self.peek() == Some(b'-') {
            self.pos += 1;
        }
        while let Some(b'0'..=b'9') = self.peek() {
            self.pos += 1;
        }
        if self.peek() == Some(b'.') {
            self.pos += 1;
            while let Some(b'0'..=b'9') = self.peek() {
                self.pos += 1;
            }
        }
        if matches!(self.peek(), Some(b'e') | Some(b'E')) {
            self.pos += 1;
            if matches!(self.peek(), Some(b'+') | Some(b'-')) {
                self.pos += 1;
            }
            while let Some(b'0'..=b'9') = self.peek() {
                self.pos += 1;
            }
        }
        let s = std::str::from_utf8(&self.bytes[start..self.pos])
            .map_err(|_| "Invalid number UTF-8".to_string())?;
        let num = s
            .parse::<f64>()
            .map_err(|_| format!("Invalid number '{}'", s))?;
        Ok(JsonValue::Number(num))
    }

    fn parse_array(&mut self) -> Result<JsonValue, String> {
        self.pos += 1; // '['
        self.skip_ws();
        let mut items = Vec::new();
        if self.peek() == Some(b']') {
            self.pos += 1;
            return Ok(JsonValue::Array(items));
        }
        loop {
            items.push(self.parse_value()?);
            self.skip_ws();
            match self.peek() {
                Some(b',') => self.pos += 1,
                Some(b']') => {
                    self.pos += 1;
                    return Ok(JsonValue::Array(items));
                }
                _ => return Err(format!("Expected ',' or ']' at {}", self.pos)),
            }
        }
    }

    fn parse_object(&mut self) -> Result<JsonValue, String> {
        self.pos += 1; // '{'
        self.skip_ws();
        let mut entries = Vec::new();
        if self.peek() == Some(b'}') {
            self.pos += 1;
            return Ok(JsonValue::Object(entries));
        }
        loop {
            self.skip_ws();
            let key = self.parse_string()?;
            self.skip_ws();
            if self.peek() != Some(b':') {
                return Err(format!("Expected ':' at {}", self.pos));
            }
            self.pos += 1;
            let val = self.parse_value()?;
            entries.push((key, val));
            self.skip_ws();
            match self.peek() {
                Some(b',') => self.pos += 1,
                Some(b'}') => {
                    self.pos += 1;
                    return Ok(JsonValue::Object(entries));
                }
                _ => return Err(format!("Expected ',' or '}}' at {}", self.pos)),
            }
        }
    }
}

pub fn parse_json(input: &str) -> Result<JsonValue, String> {
    JsonParser::new(input).parse()
}

// ============================================================================
// Kernel 1: score_routes
// ============================================================================

#[derive(Debug, Clone, PartialEq, Eq)]
pub struct RouteCandidate {
    pub id: String,
    pub text: String,
    pub tags: Vec<String>,
}

#[derive(Debug, Clone, PartialEq)]
pub struct RouteScore {
    pub id: String,
    pub score: f64,
}

fn tokenize(text: &str) -> Vec<String> {
    let mut tokens = Vec::new();
    let mut current = String::new();
    for ch in text.chars() {
        if ch.is_alphanumeric() {
            for lower in ch.to_lowercase() {
                current.push(lower);
            }
        } else if !current.is_empty() {
            tokens.push(std::mem::take(&mut current));
        }
    }
    if !current.is_empty() {
        tokens.push(current);
    }
    tokens
}

pub fn score_routes(prompt: &str, candidates: &[RouteCandidate]) -> Vec<RouteScore> {
    if candidates.is_empty() {
        return Vec::new();
    }

    let query_tokens: BTreeSet<String> = tokenize(prompt).into_iter().collect();
    if query_tokens.is_empty() {
        let mut results: Vec<RouteScore> = candidates
            .iter()
            .map(|c| RouteScore {
                id: c.id.clone(),
                score: 0.0,
            })
            .collect();
        results.sort_by(|a, b| a.id.cmp(&b.id));
        return results;
    }

    let k1 = 1.5_f64;
    let b = 0.75_f64;
    let n = candidates.len() as f64;

    let mut text_toks_per_doc: Vec<Vec<String>> = Vec::with_capacity(candidates.len());
    let mut tag_toks_per_doc: Vec<HashSet<String>> = Vec::with_capacity(candidates.len());
    let mut total_dl = 0usize;

    for cand in candidates {
        let t_toks = tokenize(&cand.text);
        total_dl += t_toks.len();
        text_toks_per_doc.push(t_toks);

        let mut tags_set = HashSet::new();
        for tag in &cand.tags {
            for tok in tokenize(tag) {
                tags_set.insert(tok);
            }
        }
        tag_toks_per_doc.push(tags_set);
    }

    let avgdl = if total_dl == 0 {
        1.0
    } else {
        (total_dl as f64) / n
    };

    // Document frequency across text OR tags
    let mut df_map: HashMap<&str, usize> = HashMap::new();
    for q in &query_tokens {
        let mut df = 0usize;
        for i in 0..candidates.len() {
            let in_text = text_toks_per_doc[i].iter().any(|t| t == q);
            let in_tags = tag_toks_per_doc[i].contains(q.as_str());
            if in_text || in_tags {
                df += 1;
            }
        }
        df_map.insert(q.as_str(), df);
    }

    let mut results = Vec::with_capacity(candidates.len());
    for (i, cand) in candidates.iter().enumerate() {
        let dl = text_toks_per_doc[i].len() as f64;
        let mut tf_map: HashMap<&str, usize> = HashMap::new();
        for tok in &text_toks_per_doc[i] {
            *tf_map.entry(tok.as_str()).or_insert(0) += 1;
        }

        let mut score = 0.0_f64;
        for q in &query_tokens {
            let df = *df_map.get(q.as_str()).unwrap_or(&0) as f64;
            let idf = ((n - df + 0.5) / (df + 0.5) + 1.0).ln();

            let tf = *tf_map.get(q.as_str()).unwrap_or(&0) as f64;
            if tf > 0.0 {
                let denom = tf + k1 * (1.0 - b + b * dl / avgdl);
                score += idf * (tf * (k1 + 1.0)) / denom;
            }
            if tag_toks_per_doc[i].contains(q.as_str()) {
                score += 1.5 * idf;
            }
        }

        results.push(RouteScore {
            id: cand.id.clone(),
            score,
        });
    }

    results.sort_by(|a, b| {
        b.score
            .total_cmp(&a.score)
            .then_with(|| a.id.cmp(&b.id))
    });
    results
}

// ============================================================================
// Kernel 2: plan_waves
// ============================================================================

#[derive(Debug, Clone, PartialEq, Eq)]
pub struct WaveTask {
    pub task_id: String,
    pub reads: Vec<String>,
    pub writes: Vec<String>,
    pub depends_on: Vec<String>,
    pub depth: i64,
}

#[derive(Debug, Clone, PartialEq, Eq)]
pub struct BernsteinConflict {
    pub task_a: String,
    pub task_b: String,
    pub kind: String,
    pub resource: String,
}

#[derive(Debug, Clone, PartialEq, Eq)]
pub struct DepthViolation {
    pub task_id: String,
    pub depth: i64,
    pub max_depth: i64,
}

#[derive(Debug, Clone, PartialEq, Eq)]
pub struct WavePlanResult {
    pub parallel_safe: bool,
    pub conflicts: Vec<BernsteinConflict>,
    pub waves: Vec<Vec<String>>,
    pub depth_violations: Vec<DepthViolation>,
}

pub fn plan_waves(
    tasks: &[WaveTask],
    max_depth: i64,
    max_parallel_per_wave: usize,
) -> WavePlanResult {
    let mut depth_violations = Vec::new();
    for task in tasks {
        if task.depth < 0 || task.depth > max_depth {
            depth_violations.push(DepthViolation {
                task_id: task.task_id.clone(),
                depth: task.depth,
                max_depth,
            });
        }
    }
    depth_violations.sort_by(|a, b| a.task_id.cmp(&b.task_id));

    let mut task_map: BTreeMap<String, &WaveTask> = BTreeMap::new();
    for t in tasks {
        task_map.insert(t.task_id.clone(), t);
    }

    let mut in_degree: BTreeMap<String, usize> = BTreeMap::new();
    let mut dependents: BTreeMap<String, Vec<String>> = BTreeMap::new();

    for id in task_map.keys() {
        in_degree.insert(id.clone(), 0);
        dependents.insert(id.clone(), Vec::new());
    }

    for (id, task) in &task_map {
        let mut seen_deps = HashSet::new();
        for dep in &task.depends_on {
            if dep != id && task_map.contains_key(dep) && seen_deps.insert(dep.as_str()) {
                *in_degree.get_mut(id).unwrap() += 1;
                dependents.get_mut(dep).unwrap().push(id.clone());
            }
        }
    }

    let mut waves: Vec<Vec<String>> = Vec::new();
    let mut scheduled_count = 0usize;

    loop {
        let ready: Vec<String> = in_degree
            .iter()
            .filter(|(_, &deg)| deg == 0)
            .map(|(id, _)| id.clone())
            .collect();

        if ready.is_empty() {
            break;
        }

        for id in &ready {
            in_degree.remove(id);
        }

        let chunk_size = if max_parallel_per_wave == 0 {
            ready.len()
        } else {
            max_parallel_per_wave
        };

        for chunk in ready.chunks(chunk_size) {
            waves.push(chunk.to_vec());
        }

        for id in &ready {
            scheduled_count += 1;
            if let Some(children) = dependents.get(id) {
                for child in children {
                    if let Some(deg) = in_degree.get_mut(child) {
                        *deg -= 1;
                    }
                }
            }
        }
    }

    let has_cycle = scheduled_count < task_map.len();

    // Symmetric Bernstein check within each wave
    let mut conflicts: Vec<BernsteinConflict> = Vec::new();
    for wave in &waves {
        for i in 0..wave.len() {
            for j in (i + 1)..wave.len() {
                let ta = task_map[&wave[i]];
                let tb = task_map[&wave[j]];

                let ra: BTreeSet<&str> = ta.reads.iter().map(|s| s.as_str()).collect();
                let wa: BTreeSet<&str> = ta.writes.iter().map(|s| s.as_str()).collect();
                let rb: BTreeSet<&str> = tb.reads.iter().map(|s| s.as_str()).collect();
                let wb: BTreeSet<&str> = tb.writes.iter().map(|s| s.as_str()).collect();

                for res in wa.intersection(&wb) {
                    conflicts.push(BernsteinConflict {
                        task_a: ta.task_id.clone(),
                        task_b: tb.task_id.clone(),
                        kind: "WAW".to_string(),
                        resource: (*res).to_string(),
                    });
                }
                for res in ra.intersection(&wb) {
                    conflicts.push(BernsteinConflict {
                        task_a: ta.task_id.clone(),
                        task_b: tb.task_id.clone(),
                        kind: "WAR".to_string(),
                        resource: (*res).to_string(),
                    });
                }
                for res in wa.intersection(&rb) {
                    conflicts.push(BernsteinConflict {
                        task_a: ta.task_id.clone(),
                        task_b: tb.task_id.clone(),
                        kind: "RAW".to_string(),
                        resource: (*res).to_string(),
                    });
                }
            }
        }
    }

    conflicts.sort_by(|a, b| {
        a.task_a
            .cmp(&b.task_a)
            .then_with(|| a.task_b.cmp(&b.task_b))
            .then_with(|| a.kind.cmp(&b.kind))
            .then_with(|| a.resource.cmp(&b.resource))
    });

    let parallel_safe = conflicts.is_empty() && depth_violations.is_empty() && !has_cycle;

    WavePlanResult {
        parallel_safe,
        conflicts,
        waves,
        depth_violations,
    }
}

// ============================================================================
// Kernel 3: diff_rgba
// ============================================================================

#[derive(Debug, Clone, PartialEq)]
pub struct DiffRgbaResult {
    pub mismatch_ratio: f64,
    pub mean_abs_delta: f64,
    pub changed_bbox: Option<[usize; 4]>,
    pub block_ssim: f64,
}

fn decode_hex_bytes(hex: &str, expected_bytes: usize) -> Result<Vec<u8>, String> {
    let bytes = hex.as_bytes();
    if bytes.len() != expected_bytes * 2 {
        return Err(format!(
            "Hex length {} does not match expected {} ({} bytes)",
            bytes.len(),
            expected_bytes * 2,
            expected_bytes
        ));
    }
    let mut out = Vec::with_capacity(expected_bytes);
    for i in (0..bytes.len()).step_by(2) {
        let hi = hex_nibble(bytes[i])?;
        let lo = hex_nibble(bytes[i + 1])?;
        out.push((hi << 4) | lo);
    }
    Ok(out)
}

fn hex_nibble(b: u8) -> Result<u8, String> {
    match b {
        b'0'..=b'9' => Ok(b - b'0'),
        b'a'..=b'f' => Ok(b - b'a' + 10),
        b'A'..=b'F' => Ok(b - b'A' + 10),
        _ => Err(format!("Invalid hex character '{}'", b as char)),
    }
}

pub fn diff_rgba(
    width: usize,
    height: usize,
    before_hex: &str,
    after_hex: &str,
) -> Result<DiffRgbaResult, String> {
    if width == 0 || height == 0 {
        return Err("Width and height must be > 0".to_string());
    }
    let total_pixels = width
        .checked_mul(height)
        .ok_or_else(|| "Image dimensions overflow".to_string())?;
    let expected_bytes = total_pixels
        .checked_mul(4)
        .ok_or_else(|| "RGBA byte count overflow".to_string())?;

    let before = decode_hex_bytes(before_hex, expected_bytes)?;
    let after = decode_hex_bytes(after_hex, expected_bytes)?;

    let mut changed_pixels = 0usize;
    let mut sum_abs_delta = 0u64;
    let mut min_x = usize::MAX;
    let mut min_y = usize::MAX;
    let mut max_x = 0usize;
    let mut max_y = 0usize;

    let mut lum_a = Vec::with_capacity(total_pixels);
    let mut lum_b = Vec::with_capacity(total_pixels);

    for y in 0..height {
        for x in 0..width {
            let idx = (y * width + x) * 4;
            let (r1, g1, b1, a1) = (before[idx], before[idx + 1], before[idx + 2], before[idx + 3]);
            let (r2, g2, b2, a2) = (after[idx], after[idx + 1], after[idx + 2], after[idx + 3]);

            if r1 != r2 || g1 != g2 || b1 != b2 || a1 != a2 {
                changed_pixels += 1;
                if x < min_x {
                    min_x = x;
                }
                if y < min_y {
                    min_y = y;
                }
                if x > max_x {
                    max_x = x;
                }
                if y > max_y {
                    max_y = y;
                }
            }

            sum_abs_delta += (r1.abs_diff(r2) as u64)
                + (g1.abs_diff(g2) as u64)
                + (b1.abs_diff(b2) as u64)
                + (a1.abs_diff(a2) as u64);

            lum_a.push(0.299 * (r1 as f64) + 0.587 * (g1 as f64) + 0.114 * (b1 as f64));
            lum_b.push(0.299 * (r2 as f64) + 0.587 * (g2 as f64) + 0.114 * (b2 as f64));
        }
    }

    let mismatch_ratio = (changed_pixels as f64) / (total_pixels as f64);
    let mean_abs_delta = (sum_abs_delta as f64) / ((expected_bytes as f64) * 255.0);
    let changed_bbox = if changed_pixels > 0 {
        Some([min_x, min_y, max_x, max_y])
    } else {
        None
    };

    let block_ssim = compute_block_ssim(width, height, &lum_a, &lum_b);

    Ok(DiffRgbaResult {
        mismatch_ratio,
        mean_abs_delta,
        changed_bbox,
        block_ssim,
    })
}

fn compute_block_ssim(width: usize, height: usize, lum_a: &[f64], lum_b: &[f64]) -> f64 {
    const C1: f64 = 6.5025; // (0.01 * 255)^2
    const C2: f64 = 58.5225; // (0.03 * 255)^2

    let step_x = if width < 8 { width } else { 8 };
    let step_y = if height < 8 { height } else { 8 };

    let mut ssim_sum = 0.0_f64;
    let mut block_count = 0usize;

    let mut by = 0usize;
    while by < height {
        let y_end = (by + step_y).min(height);
        let mut bx = 0usize;
        while bx < width {
            let x_end = (bx + step_x).min(width);
            let mut count = 0usize;
            let mut sum_a = 0.0_f64;
            let mut sum_b = 0.0_f64;

            for y in by..y_end {
                let row = y * width;
                for x in bx..x_end {
                    let idx = row + x;
                    sum_a += lum_a[idx];
                    sum_b += lum_b[idx];
                    count += 1;
                }
            }

            let n = count as f64;
            let mu_a = sum_a / n;
            let mu_b = sum_b / n;

            let mut var_a = 0.0_f64;
            let mut var_b = 0.0_f64;
            let mut cov = 0.0_f64;

            for y in by..y_end {
                let row = y * width;
                for x in bx..x_end {
                    let idx = row + x;
                    let da = lum_a[idx] - mu_a;
                    let db = lum_b[idx] - mu_b;
                    var_a += da * da;
                    var_b += db * db;
                    cov += da * db;
                }
            }

            var_a /= n;
            var_b /= n;
            cov /= n;

            let num = (2.0 * mu_a * mu_b + C1) * (2.0 * cov + C2);
            let den = (mu_a * mu_a + mu_b * mu_b + C1) * (var_a + var_b + C2);
            ssim_sum += if den == 0.0 { 1.0 } else { num / den };
            block_count += 1;

            bx += step_x;
        }
        by += step_y;
    }

    if block_count == 0 {
        1.0
    } else {
        ssim_sum / (block_count as f64)
    }
}

// ============================================================================
// Worker JSON Dispatcher
// ============================================================================

fn error_json(msg: &str) -> String {
    JsonValue::Object(vec![
        ("ok".to_string(), JsonValue::Bool(false)),
        ("error".to_string(), JsonValue::Str(msg.to_string())),
    ])
    .to_json()
}

pub fn handle_request_json(input: &str) -> String {
    let val = match parse_json(input) {
        Ok(v) => v,
        Err(e) => return error_json(&format!("JSON parse error: {}", e)),
    };

    let op = match val.get("op").and_then(|v| v.as_str()) {
        Some(s) => s,
        None => return error_json("Missing or invalid 'op' field"),
    };

    match op {
        "score_routes" => handle_score_routes(&val),
        "plan_waves" => handle_plan_waves(&val),
        "diff_rgba" => handle_diff_rgba(&val),
        other => error_json(&format!("Unknown op '{}'", other)),
    }
}

fn handle_score_routes(val: &JsonValue) -> String {
    let prompt = val
        .get("prompt")
        .and_then(|v| v.as_str())
        .unwrap_or("");
    let cand_arr = match val.get("candidates").and_then(|v| v.as_array()) {
        Some(arr) => arr,
        None => return error_json("Missing 'candidates' array"),
    };

    let mut candidates = Vec::with_capacity(cand_arr.len());
    for item in cand_arr {
        let id = item
            .get("id")
            .and_then(|v| v.as_str())
            .unwrap_or("")
            .to_string();
        let text = item
            .get("text")
            .and_then(|v| v.as_str())
            .unwrap_or("")
            .to_string();
        let tags = item
            .get("tags")
            .and_then(|v| v.as_array())
            .map(|arr| {
                arr.iter()
                    .filter_map(|t| t.as_str().map(str::to_string))
                    .collect()
            })
            .unwrap_or_default();
        candidates.push(RouteCandidate { id, text, tags });
    }

    let scores = score_routes(prompt, &candidates);
    let results_json = scores
        .into_iter()
        .map(|s| {
            JsonValue::Object(vec![
                ("id".to_string(), JsonValue::Str(s.id)),
                ("score".to_string(), JsonValue::Number(s.score)),
            ])
        })
        .collect();

    JsonValue::Object(vec![
        ("ok".to_string(), JsonValue::Bool(true)),
        ("results".to_string(), JsonValue::Array(results_json)),
    ])
    .to_json()
}

fn handle_plan_waves(val: &JsonValue) -> String {
    let tasks_arr = match val.get("tasks").and_then(|v| v.as_array()) {
        Some(arr) => arr,
        None => return error_json("Missing 'tasks' array"),
    };
    let max_depth = val.get("max_depth").and_then(|v| v.as_i64()).unwrap_or(5);
    let max_parallel = val
        .get("max_parallel_per_wave")
        .and_then(|v| v.as_usize())
        .unwrap_or(4);

    let mut tasks = Vec::with_capacity(tasks_arr.len());
    for item in tasks_arr {
        let task_id = item
            .get("task_id")
            .and_then(|v| v.as_str())
            .unwrap_or("")
            .to_string();
        let reads = extract_str_list(item.get("reads"));
        let writes = extract_str_list(item.get("writes"));
        let depends_on = extract_str_list(item.get("depends_on"));
        let depth = item.get("depth").and_then(|v| v.as_i64()).unwrap_or(0);
        tasks.push(WaveTask {
            task_id,
            reads,
            writes,
            depends_on,
            depth,
        });
    }

    let plan = plan_waves(&tasks, max_depth, max_parallel);

    let conflicts_json = plan
        .conflicts
        .into_iter()
        .map(|c| {
            JsonValue::Object(vec![
                ("task_a".to_string(), JsonValue::Str(c.task_a)),
                ("task_b".to_string(), JsonValue::Str(c.task_b)),
                ("kind".to_string(), JsonValue::Str(c.kind)),
                ("resource".to_string(), JsonValue::Str(c.resource)),
            ])
        })
        .collect();

    let waves_json = plan
        .waves
        .into_iter()
        .map(|w| JsonValue::Array(w.into_iter().map(JsonValue::Str).collect()))
        .collect();

    let violations_json = plan
        .depth_violations
        .into_iter()
        .map(|d| {
            JsonValue::Object(vec![
                ("task_id".to_string(), JsonValue::Str(d.task_id)),
                ("depth".to_string(), JsonValue::Number(d.depth as f64)),
                (
                    "max_depth".to_string(),
                    JsonValue::Number(d.max_depth as f64),
                ),
            ])
        })
        .collect();

    JsonValue::Object(vec![
        ("ok".to_string(), JsonValue::Bool(true)),
        (
            "parallel_safe".to_string(),
            JsonValue::Bool(plan.parallel_safe),
        ),
        ("conflicts".to_string(), JsonValue::Array(conflicts_json)),
        ("waves".to_string(), JsonValue::Array(waves_json)),
        (
            "depth_violations".to_string(),
            JsonValue::Array(violations_json),
        ),
    ])
    .to_json()
}

fn extract_str_list(val: Option<&JsonValue>) -> Vec<String> {
    val.and_then(|v| v.as_array())
        .map(|arr| {
            arr.iter()
                .filter_map(|x| x.as_str().map(str::to_string))
                .collect()
        })
        .unwrap_or_default()
}

fn handle_diff_rgba(val: &JsonValue) -> String {
    let width = match val.get("width").and_then(|v| v.as_usize()) {
        Some(w) => w,
        None => return error_json("Missing or invalid 'width'"),
    };
    let height = match val.get("height").and_then(|v| v.as_usize()) {
        Some(h) => h,
        None => return error_json("Missing or invalid 'height'"),
    };
    let before_hex = match val.get("before_hex").and_then(|v| v.as_str()) {
        Some(s) => s,
        None => return error_json("Missing 'before_hex'"),
    };
    let after_hex = match val.get("after_hex").and_then(|v| v.as_str()) {
        Some(s) => s,
        None => return error_json("Missing 'after_hex'"),
    };

    match diff_rgba(width, height, before_hex, after_hex) {
        Ok(res) => {
            let bbox_json = match res.changed_bbox {
                Some([x0, y0, x1, y1]) => JsonValue::Array(vec![
                    JsonValue::Number(x0 as f64),
                    JsonValue::Number(y0 as f64),
                    JsonValue::Number(x1 as f64),
                    JsonValue::Number(y1 as f64),
                ]),
                None => JsonValue::Null,
            };

            JsonValue::Object(vec![
                ("ok".to_string(), JsonValue::Bool(true)),
                (
                    "mismatch_ratio".to_string(),
                    JsonValue::Number(res.mismatch_ratio),
                ),
                (
                    "mean_abs_delta".to_string(),
                    JsonValue::Number(res.mean_abs_delta),
                ),
                ("changed_bbox".to_string(), bbox_json),
                ("block_ssim".to_string(), JsonValue::Number(res.block_ssim)),
            ])
            .to_json()
        }
        Err(e) => error_json(&e),
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn test_json_roundtrip() {
        let raw = r#"{"op":"score_routes","prompt":"hello\n\"world\"","n":42,"ok":true,"arr":[1,2.5,null]}"#;
        let parsed = parse_json(raw).expect("valid json");
        assert_eq!(parsed.get("op").and_then(|v| v.as_str()), Some("score_routes"));
        assert_eq!(
            parsed.get("prompt").and_then(|v| v.as_str()),
            Some("hello\n\"world\"")
        );
        assert_eq!(parsed.get("n").and_then(|v| v.as_i64()), Some(42));
        let re = parsed.to_json();
        let reparsed = parse_json(&re).expect("reparse");
        assert_eq!(parsed, reparsed);
    }

    #[test]
    fn test_score_routes_deterministic_and_tag_boost() {
        let candidates = vec![
            RouteCandidate {
                id: "b".to_string(),
                text: "database migration helper".to_string(),
                tags: vec!["sql".to_string()],
            },
            RouteCandidate {
                id: "a".to_string(),
                text: "rust routing engine".to_string(),
                tags: vec!["rust".to_string(), "routing".to_string()],
            },
            RouteCandidate {
                id: "c".to_string(),
                text: "routing guide".to_string(),
                tags: vec![],
            },
        ];

        let scores = score_routes("rust routing", &candidates);
        assert_eq!(scores.len(), 3);
        assert_eq!(scores[0].id, "a");
        assert!(scores[0].score > scores[1].score);
        assert_eq!(scores[2].id, "b");
        assert_eq!(scores[2].score, 0.0);
    }

    #[test]
    fn test_plan_waves_safe_and_conflicts() {
        let tasks = vec![
            WaveTask {
                task_id: "t1".to_string(),
                reads: vec!["a.rs".to_string()],
                writes: vec!["b.rs".to_string()],
                depends_on: vec![],
                depth: 1,
            },
            WaveTask {
                task_id: "t2".to_string(),
                reads: vec!["b.rs".to_string()],
                writes: vec!["c.rs".to_string()],
                depends_on: vec![],
                depth: 1,
            },
            WaveTask {
                task_id: "t3".to_string(),
                reads: vec!["c.rs".to_string()],
                writes: vec!["d.rs".to_string()],
                depends_on: vec!["t1".to_string(), "t2".to_string()],
                depth: 2,
            },
        ];

        let plan = plan_waves(&tasks, 5, 4);
        assert!(!plan.parallel_safe);
        assert_eq!(plan.waves, vec![vec!["t1", "t2"], vec!["t3"]]);
        assert_eq!(plan.conflicts.len(), 1);
        assert_eq!(plan.conflicts[0].kind, "RAW");
        assert_eq!(plan.conflicts[0].resource, "b.rs");
    }

    #[test]
    fn test_plan_waves_disjoint_and_depth_violation() {
        let tasks = vec![
            WaveTask {
                task_id: "t1".to_string(),
                reads: vec!["x.py".to_string()],
                writes: vec!["y.py".to_string()],
                depends_on: vec![],
                depth: 1,
            },
            WaveTask {
                task_id: "t2".to_string(),
                reads: vec!["x.py".to_string()],
                writes: vec!["z.py".to_string()],
                depends_on: vec![],
                depth: 6,
            },
        ];

        let plan = plan_waves(&tasks, 5, 4);
        assert!(!plan.parallel_safe);
        assert!(plan.conflicts.is_empty());
        assert_eq!(plan.depth_violations.len(), 1);
        assert_eq!(plan.depth_violations[0].task_id, "t2");
    }

    #[test]
    fn test_diff_rgba_identical_and_changed() {
        let black_2x2 = "000000ff000000ff000000ff000000ff";
        let res_same = diff_rgba(2, 2, black_2x2, black_2x2).expect("same");
        assert_eq!(res_same.mismatch_ratio, 0.0);
        assert_eq!(res_same.mean_abs_delta, 0.0);
        assert_eq!(res_same.changed_bbox, None);
        assert!((res_same.block_ssim - 1.0).abs() < 1e-9);

        let mod_2x2 = "000000ff000000ff000000ffffffffff";
        let res_diff = diff_rgba(2, 2, black_2x2, mod_2x2).expect("diff");
        assert!((res_diff.mismatch_ratio - 0.25).abs() < 1e-9);
        assert!(res_diff.mean_abs_delta > 0.0);
        assert_eq!(res_diff.changed_bbox, Some([1, 1, 1, 1]));
        assert!(res_diff.block_ssim < 1.0);
    }

    #[test]
    fn test_handle_request_json_dispatch() {
        let req = r#"{"op":"plan_waves","tasks":[{"task_id":"a","reads":["r"],"writes":["w1"],"depends_on":[],"depth":0},{"task_id":"b","reads":["r"],"writes":["w2"],"depends_on":[],"depth":0}],"max_depth":3,"max_parallel_per_wave":2}"#;
        let resp = handle_request_json(req);
        let parsed = parse_json(&resp).expect("valid resp");
        assert_eq!(parsed.get("ok"), Some(&JsonValue::Bool(true)));
        assert_eq!(parsed.get("parallel_safe"), Some(&JsonValue::Bool(true)));
    }
}
