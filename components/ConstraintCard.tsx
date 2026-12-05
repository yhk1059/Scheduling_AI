"use client";

import { type ReactNode, useState } from "react";

import type { Priority } from "@/lib/rules";
import {
  applyShiftChange,
  type CardPatch,
  type Comparison,
  comparisonOf,
  currentPeriod,
  type Hardness,
  isLeaveRule,
  refEmployees,
  type ShiftChangeCard,
  useAppStore,
} from "@/lib/store";
import { dayHeader, monthDay, type PeriodRange } from "@/lib/period";
import type { ConstraintSpec, Employee, RuleExample } from "@/lib/types.gen";
import { describeRule, describeShiftChange, hardnessLabel, josa, presetName, ruleQuote } from "@/lib/wording";

import Dialog from "./Dialog";
import RuleText from "./RuleText";
import { previewRange } from "./RulesStep";
import { cellText, codeClass } from "./ScheduleStep";
import { ui } from "./ui";
import { QuoteGlyph } from "./Wordmark";

/** 휴가 모양과 칸 고정은 항상 반드시다(토글을 막는다). */
const alwaysHard = (c: ConstraintSpec) => c.type === "fixed_assignment" || isLeaveRule(c);

// --- 수정 폼: 조정 가능한 값(values)만 고친다(식 구조는 다시 말로 입력, ADR-019) ---

interface Field {
  /** 값 이름(Rule.values의 키) */
  key: string;
  label: string;
}

function fieldsOf(c: ConstraintSpec): Field[] {
  if (c.type === "fixed_assignment" || isLeaveRule(c)) return [];
  return Object.entries(c.values ?? {}).map(([key, v]) => ({ key, label: v.label }));
}

type Draft = Record<string, string>;

function toDraft(c: ConstraintSpec): Draft {
  if (c.type !== "rule") return {};
  return Object.fromEntries(Object.entries(c.values ?? {}).map(([key, v]) => [key, String(v.value)]));
}

/** 폼 값을 숫자로 바꾼다. 잘못된 값이 있으면 오류 문구를 돌려준다. */
function fromDraft(c: ConstraintSpec, draft: Draft): { values: Record<string, number> } | { error: string } {
  const values: Record<string, number> = {};
  for (const { key, label } of fieldsOf(c)) {
    const v = draft[key].trim();
    if (!/^\d+(\.\d+)?$/.test(v)) return { error: `${label}: 0 이상의 숫자를 입력해 주세요` };
    values[key] = Number(v);
  }
  if (values.min != null && values.max != null && values.min > values.max) return { error: "최소가 최대보다 커요" };
  return { values };
}

function FieldInput({ field, value, onChange }: { field: Field; value: string; onChange: (v: string) => void }) {
  return (
    <label className="flex flex-col gap-1">
      <span className={ui.label}>{field.label}</span>
      <input inputMode="decimal" value={value} onChange={(e) => onChange(e.target.value)} className={`${ui.input} h-8! w-20 font-mono`} />
    </label>
  );
}

const COMPARISONS: { value: Comparison; label: string }[] = [
  { value: "ge", label: "이상" },
  { value: "eq", label: "정확히" },
];

/** 비교 하나에 값이 걸린 세기 규칙만 이상·정확히를 고른다(식 구조에서 연 유일한 예외). */
function ComparisonSelect({ value, onChange }: { value: Comparison; onChange: (op: Comparison) => void }) {
  return (
    <label className="flex flex-col gap-1">
      <span className="sr-only">비교</span>
      <select value={value} onChange={(e) => onChange(e.target.value as Comparison)} className={`${ui.input} h-8! px-2`}>
        {COMPARISONS.map((c) => (
          <option key={c.value} value={c.value}>
            {c.label}
          </option>
        ))}
      </select>
    </label>
  );
}

// --- 예시 판정 띠: 서버가 샘플 근무표에서 찾은 위반 사례(ADR-019). 클라이언트는 그리기만 한다 ---

const STRIP_CELL = "inline-flex w-6 h-6 rounded-xs items-center justify-center font-mono";

function ExampleStrip({
  example,
  employees,
  range,
}: {
  example: RuleExample;
  employees: Employee[];
  range: PeriodRange;
}) {
  const config = useAppStore((s) => s.shop?.config);
  const nameOf = (id: string) => employees.find((n) => n.id === id)?.name ?? "직원";
  const marked = (id: string, d: number) => example.marks.some(([m, md]) => m === id && md === d);
  return (
    <div className="flex min-w-0 flex-col gap-1.5 overflow-x-auto">
      <p className="text-xs font-semibold text-error">{example.detail}</p>
      <table className="border-separate border-spacing-x-0.5 border-spacing-y-0.5">
        <thead>
          <tr>
            <th scope="col" className="sr-only">
              직원
            </th>
            {example.days.map((d, i) => (
              <th key={d} scope="col" className="w-6 text-center font-mono text-[11px] font-medium whitespace-nowrap text-muted">
                {i === 0 ? monthDay(range, d) : dayHeader(range, d)}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {example.employee_ids.map((id) => (
            <tr key={id}>
              <th scope="row" className="max-w-[96px] truncate pr-1.5 text-left text-xs font-medium text-ink">
                {nameOf(id)}
              </th>
              {example.days.map((d, i) => {
                const code = example.cells[id]?.[i] ?? "";
                const bad = marked(id, d);
                const [m, dom] = monthDay(range, d).split("/");
                return (
                  <td
                    key={d}
                    aria-label={`${nameOf(id)} ${m}월 ${dom}일 ${code}${bad ? " 어긋남" : ""}`}
                    className="p-0"
                  >
                    <span
                      className={`${STRIP_CELL} ${codeClass(code, config)} ${bad ? "ring-1 ring-error" : ""}`}
                    >
                      {cellText(code)}
                    </span>
                  </td>
                );
              })}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

function Examples({
  examples,
  employees,
  range,
}: {
  examples: RuleExample[];
  employees: Employee[];
  range: PeriodRange;
}) {
  return (
    <div className="flex flex-col gap-2">
      <p className={ui.help}>이런 근무면 이 규칙에 어긋나요</p>
      <ExampleStrip example={examples[0]} employees={employees} range={range} />
    </div>
  );
}

// --- 아이콘 ---

function WarningIcon() {
  return (
    <svg aria-hidden="true" viewBox="0 0 14 14" className="size-3.5" fill="none" stroke="currentColor" strokeWidth={1.6}>
      <path d="M7 1.8 12.8 12H1.2Z" strokeLinejoin="round" />
      <path d="M7 5.6v3M7 10.2v.1" strokeLinecap="round" />
    </svg>
  );
}

// --- 카드: 내 말(원문)과 "이렇게 읽었어요" 해석이 이어지는 답장 모양 ---

const CARD = "flex flex-col gap-3.5 rounded-3xl border bg-white px-6 py-5";

function Quote({ text, dim = false, compact = false }: { text: string; dim?: boolean; compact?: boolean }) {
  return (
    <p className={`flex items-start gap-1.5 ${compact ? "text-sm" : "text-[15px]"} leading-5 ${dim ? "text-muted" : "text-ink"}`}>
      <QuoteGlyph size={compact ? 16 : 20} />
      <span>{text}</span>
    </p>
  );
}

function Reading({ sentence, dim = false, children }: { sentence: ReactNode; dim?: boolean; children?: ReactNode }) {
  return (
    <div className="ml-2 flex flex-col gap-2.5 border-l-2 border-line pl-3.5">
      <div className="flex flex-col gap-1">
        <span className={`${ui.eyebrow} text-[11px]!`}>이렇게 읽었어요</span>
        <p className={`text-base font-semibold leading-snug tracking-[-0.01em] ${dim ? "text-muted" : "text-ink"}`}>{sentence}</p>
      </div>
      {children}
    </div>
  );
}

export function HardnessToggle({
  value,
  disabled,
  onChange,
  label = "반드시/가능하면",
  title,
}: {
  value: Hardness;
  disabled: boolean;
  onChange: (h: Hardness) => void;
  label?: string;
  title?: string;
}) {
  return (
    <div
      role="group"
      aria-label={label}
      title={title}
      className="inline-flex overflow-hidden rounded-md border border-line-strong"
    >
      {(["hard", "soft"] as const).map((h) => (
        <button
          key={h}
          type="button"
          disabled={disabled}
          aria-pressed={value === h}
          onClick={() => onChange(h)}
          className="h-7 bg-white px-3 text-xs font-medium text-muted focus-visible:-outline-offset-2 disabled:cursor-not-allowed aria-pressed:bg-ink aria-pressed:text-white"
        >
          {hardnessLabel(h)}
        </button>
      ))}
    </div>
  );
}

const PRIORITIES: { value: Priority; label: string }[] = [
  { value: "high", label: "높음" },
  { value: "normal", label: "보통" },
  { value: "low", label: "낮음" },
];

/** '가능하면' 규칙의 중요도(높음·보통·낮음). */
function PrioritySelect({ value, disabled, onChange }: { value: Priority; disabled: boolean; onChange: (p: Priority) => void }) {
  return (
    <label className="flex items-center gap-1.5">
      <span className={ui.label}>중요도</span>
      <select
        value={value}
        disabled={disabled}
        onChange={(e) => onChange(e.target.value as Priority)}
        className={`${ui.input} h-7! px-2 text-xs`}
      >
        {PRIORITIES.map((p) => (
          <option key={p.value} value={p.value}>
            {p.label}
          </option>
        ))}
      </select>
    </label>
  );
}

/** 직원 선호 반영 기본 카드(ADR-028). 식·예시·반드시 토글 없이 중요도와 끄기만 있다. */
export function StaffPreferenceCard() {
  const level = useAppStore((s) => s.shop?.staffPreference ?? "low");
  const setStaffPreference = useAppStore((s) => s.setStaffPreference);
  const off = level === "off";
  return (
    <article className={`${CARD} ${off ? "border-line" : "border-line-strong"}`}>
      <div className="flex items-center justify-between gap-3">
        <h3 className={ui.cardTitle}>직원 선호 반영</h3>
        <span className={`${ui.badge} bg-soft text-body`}>가능하면</span>
      </div>
      <Reading sentence="직원이 칠한 선호 시간을 되도록 반영해요" dim={off} />
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex items-center gap-2">
          <span title="매장마다 처음부터 있는 규칙이에요. 지울 수는 없고 끌 수 있어요" className={`${ui.badge} bg-soft text-body`}>
            기본 규칙
          </span>
          {off && <span className={`${ui.badge} bg-soft text-muted`}>매장 조건에서 꺼짐</span>}
        </div>
        <div className="flex items-center gap-3">
          <PrioritySelect value={off ? "low" : level} disabled={off} onChange={(p) => setStaffPreference(p)} />
          <button type="button" onClick={() => setStaffPreference(off ? "low" : "off")} className={ui.textSm}>
            {off ? "다시 켜기" : "매장 조건에서 끄기"}
          </button>
        </div>
      </div>
    </article>
  );
}

/** 설정 변경 카드(근무 형태). [적용]하면 근무 형태가 바뀌고, 삭제하면 딸린 규칙 카드도 지운다. */
export function ShiftChangeCardView({ card }: { card: ShiftChangeCard }) {
  const config = useAppStore((s) => s.shop?.config);
  if (!config) return null;
  const store = useAppStore.getState();
  return (
    <article className={`${CARD} border-line-strong`}>
      <div className="flex items-center justify-between gap-3">
        <h3 className={ui.cardTitle}>근무조</h3>
        <span className={`${ui.badge} bg-soft text-body`}>근무조</span>
      </div>
      {card.source_text && <Quote text={card.source_text} />}
      <Reading sentence={describeShiftChange(card.change, config)} />
      <div className="flex items-center justify-between gap-3">
        <span className={`${ui.badge} bg-warn-soft text-warn`}>적용 대기</span>
        <div className="flex items-center gap-1">
          <button type="button" onClick={() => store.removeRule(card.id)} className={ui.danger}>
            삭제
          </button>
          <button type="button" onClick={() => store.applyRule(card.id)} className={ui.primarySm}>
            적용
          </button>
        </div>
      </div>
    </article>
  );
}

export default function ConstraintCard({
  card,
  pending,
  replaces,
  conflict,
  onApplied,
  busy = false,
  off = false,
  onToggleOff,
  readOnly = false,
  withConfig,
  compact = false,
  appliedLabel = "적용됨",
}: {
  card: ConstraintSpec;
  pending: boolean;
  /** 적용하면 대체될 기존 제약 */
  replaces?: ConstraintSpec;
  /** 적용하면 함께 지킬 수 없게 되는 기존 필요 인원 규칙(step 0 findCoverageConflict). 대기 카드에만 */
  conflict?: ConstraintSpec;
  /** [적용] 직후 호출(③ 운영 중 변경의 재풀이) */
  onApplied?: () => void;
  /** 요청 중이면 [적용]을 막는다 */
  busy?: boolean;
  /** 이 기간에 꺼져 있는지(disabledIds) */
  off?: boolean;
  /** 주면 [이번 근무표에서만 끄기]/[다시 켜기]를 둔다. 원본은 바꾸지 않는다 */
  onToggleOff?: (off: boolean) => void;
  /** 기간 화면의 매장 규칙: 수정·삭제·hard/soft 변경 없이 끄고 켜기만 한다 */
  readOnly?: boolean;
  /** 딸린 카드: [적용]하면 함께 적용되는 설정 변경 카드의 근무 코드 */
  withConfig?: string;
  /** 좁은 자리(③ 예외 입력 패널)의 작은 변형: 제목 14, 원문 14, 패딩 px-4 py-3.5 */
  compact?: boolean;
  /** 적용된 카드의 배지 글자(확정 근무표의 변경 카드) */
  appliedLabel?: string;
}) {
  const shop = useAppStore((s) => s.shop);
  const period = useAppStore(currentPeriod);

  const [draft, setDraft] = useState<Draft | null>(null);
  const [op, setOp] = useState<Comparison | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [showExamples, setShowExamples] = useState(false);
  const [confirmDelete, setConfirmDelete] = useState(false);

  // 매장 규칙은 매장에, 요청은 지금 기간에 반영한다
  const isRule = card.scope === "shop";
  if (!shop || (!isRule && !period)) return null;
  // 기간이 아직 없으면(매장 설정) 다음 기간 범위로 날짜를 보여 준다
  const range = period ?? previewRange(shop.unit);
  const employees = shop.employees.filter((n) => n.active);
  const store = useAppStore.getState();
  const applyCard = (id: string) => (isRule ? store.applyRule(id) : store.applyRequest(period!.id, id));
  const updateCard = (id: string, patch: CardPatch) =>
    isRule ? store.updateRule(id, patch) : store.updateRequest(period!.id, id, patch);
  const setValue = (id: string, name: string, value: number) =>
    isRule ? store.setRuleValue(id, name, value) : store.setRequestValue(period!.id, id, name, value);
  const setComparison = (id: string, op: Comparison) =>
    isRule ? store.setRuleComparison(id, op) : store.setRequestComparison(period!.id, id, op);
  const removeCard = (id: string) => (isRule ? store.removeRule(id) : store.removeRequest(period!.id, id));
  // 기본 규칙(필요 인원)은 [삭제] 대신 [끄기]다. 매장 규칙 원본에서 끈 것(enabled=false)
  const isDefault = card.type === "rule" && card.default === true;
  const shopOff = isDefault && !pending && !readOnly && card.enabled === false;
  const dim = off || shopOff;

  const orphan = refEmployees(card).some((id) => !employees.some((n) => n.id === id));
  const fields = fieldsOf(card);
  const editable = fields.length > 0;
  // 대기 중인 설정 변경(새 코드)도 이름으로 읽히게 합쳐서 문장을 만든다
  const config = isRule ? shop.pendingConfig.reduce((c, x) => applyShiftChange(c, x.change), shop.config) : shop.config;
  const isBalance = card.type === "rule" && card.body.kind === "balance";
  const examples = (isRule ? shop.examples : period?.examples)?.[card.id] ?? [];
  // 폼으로 만든 필요 인원은 해석 문장, 원문 하나가 카드 여럿이면 원문과 해석 문장으로 가리킨다
  const conflictName = conflict && ruleQuote(conflict, shop.rules, config, employees, range);
  const hardness: Hardness = alwaysHard(card) ? "hard" : (card.hardness ?? (isBalance ? "soft" : "hard"));
  const hardnessDisabled = readOnly || alwaysHard(card);

  const save = () => {
    if (!draft) return;
    const out = fromDraft(card, draft);
    if ("error" in out) {
      setError(out.error);
      return;
    }
    for (const [name, value] of Object.entries(out.values)) setValue(card.id, name, value);
    // 값 먼저, 비교 다음
    if (op && op !== comparisonOf(card)) setComparison(card.id, op);
    setDraft(null);
    setError(null);
  };

  return (
    <article className={`${CARD} ${compact ? "px-4! py-3.5!" : ""} ${pending ? "border-transparent bg-accent-soft!" : "border-line"}`}>
      <div className="flex flex-wrap items-center justify-between gap-3">
        <h3 className={compact ? "text-sm font-semibold text-ink" : ui.cardTitle}>{presetName(card)}</h3>
        {/* 휴가 카드는 항상 반드시라 토글 대신 배지를 둔다 */}
        {isLeaveRule(card) ? (
          <span className={`${ui.badge} bg-ink text-white`}>반드시</span>
        ) : (
          <div className="flex items-center gap-2">
            {hardness === "soft" && card.type !== "fixed_assignment" && (
              <PrioritySelect
                value={card.priority ?? (isBalance ? "low" : "normal")}
                disabled={readOnly}
                onChange={(priority) => updateCard(card.id, { priority })}
              />
            )}
            <HardnessToggle
              value={hardness}
              disabled={hardnessDisabled}
              title={hardnessDisabled ? "휴가와 고정 근무는 항상 반드시예요" : undefined}
              onChange={(hardness) => updateCard(card.id, { hardness })}
            />
          </div>
        )}
      </div>
      <Quote text={card.source_text} dim={dim} compact={compact} />

      <Reading sentence={<RuleText sentence={describeRule(card, config, employees, range)} />} dim={dim}>
        {draft && (
          <div className="flex flex-col gap-2.5 rounded-sm border border-line px-2.5 py-2">
            <div className="flex flex-wrap items-end gap-3">
              {fields.map((f) => (
                <FieldInput key={f.key} field={f} value={draft[f.key]} onChange={(v) => setDraft({ ...draft, [f.key]: v })} />
              ))}
              {op && <ComparisonSelect value={op} onChange={setOp} />}
            </div>
            {error && <p className={ui.error}>{error}</p>}
            <p className={ui.help}>{op ? "값과 이상/정확히만 바꿀 수 있어요. 다른 건 말로 다시 적어 주세요" : "바꾸려면 말로 다시 적어 주세요"}</p>
          </div>
        )}

        {examples.length > 0 && (
          <div className="flex flex-col gap-2">
            <button
              type="button"
              aria-expanded={showExamples}
              onClick={() => setShowExamples(!showExamples)}
              className={`${ui.textSm} self-start`}
            >
              {showExamples ? "예시 접기" : "어긋나는 예 보기"}
            </button>
            {showExamples && <Examples examples={examples} employees={shop.employees} range={range} />}
          </div>
        )}
      </Reading>

      {orphan && (
        <p className="flex items-center gap-1.5 text-xs font-medium text-warn">
          <WarningIcon />
          명단에 없는 직원을 가리켜요. 삭제하거나 명단을 고쳐 주세요.
        </p>
      )}

      {pending && conflict && conflictName && (
        <p className="flex flex-wrap items-center gap-1.5 text-xs font-medium text-warn">
          <WarningIcon />
          기존 규칙 {conflictName}{josa(conflictName, "과", "와")} 함께 지킬 수 없어요
          <button type="button" onClick={() => store.removeRule(conflict.id)} className={ui.textSm}>
            기존 규칙 끄기
          </button>
          <span className="font-normal text-muted">매장 조건에서 꺼져요</span>
        </p>
      )}

      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex items-center gap-2">
          {isDefault && (
            <span title="매장마다 처음부터 있는 규칙이에요. 지울 수는 없고 끌 수 있어요" className={`${ui.badge} bg-soft text-body`}>
              기본 규칙
            </span>
          )}
          {off ? (
            <span className={`${ui.badge} bg-warn-soft text-warn`}>이번 근무표에서 꺼짐</span>
          ) : shopOff ? (
            <>
              <span className={`${ui.badge} bg-soft text-muted`}>매장 조건에서 꺼짐</span>
              {/* 매장 설정 탭에서는 그 화면이 곧 매장 설정이라 두지 않는다 */}
              {onToggleOff && <span className={ui.help}>매장 설정에서도 꺼졌어요. 다음 근무표에도 적용돼요</span>}
            </>
          ) : pending ? (
            <span className={`${ui.badge} bg-warn-soft text-warn`}>적용 대기</span>
          ) : (
            <span className={`${ui.badge} bg-ok-soft text-ok`}>{appliedLabel}</span>
          )}
          {pending && replaces && (
            <span className="text-xs font-medium text-muted" title={`“${replaces.source_text}”`}>
              기존 규칙 대체
            </span>
          )}
        </div>
        <div className="flex flex-wrap items-center gap-1">
          {draft ? (
            <>
              <button
                type="button"
                onClick={() => {
                  setDraft(null);
                  setError(null);
                }}
                className={ui.textSm}
              >
                취소
              </button>
              <button type="button" onClick={save} className={ui.primarySm}>
                저장
              </button>
            </>
          ) : pending ? (
            <>
              <button type="button" onClick={() => removeCard(card.id)} className={ui.danger}>
                삭제
              </button>
              {withConfig && (
                <span className="ml-2 text-xs font-medium text-muted">
                  근무 코드 <span className="font-mono">{withConfig}</span> 추가가 함께 적용돼요
                </span>
              )}
              <button
                type="button"
                disabled={busy}
                onClick={() => {
                  applyCard(card.id);
                  onApplied?.();
                }}
                className={ui.primarySm}
              >
                적용
              </button>
            </>
          ) : readOnly ? (
            onToggleOff && (
              <button type="button" disabled={busy} onClick={() => onToggleOff(!off)} className={ui.textSm}>
                {off ? "다시 켜기" : "이번 근무표에서만 끄기"}
              </button>
            )
          ) : (
            <>
              {!isDefault && (
                <button type="button" onClick={() => setConfirmDelete(true)} className={ui.danger}>
                  삭제
                </button>
              )}
              {/* 매장 조건에서 꺼진 규칙은 이번 근무표만 끌 것이 없다 */}
              {onToggleOff && (off || !shopOff) && (
                <button type="button" disabled={busy} onClick={() => onToggleOff(!off)} className={ui.textSm}>
                  {off ? "다시 켜기" : "이번 근무표에서만 끄기"}
                </button>
              )}
              {editable && (
                <button
                  type="button"
                  onClick={() => {
                    setDraft(toDraft(card));
                    setOp(comparisonOf(card));
                  }}
                  className={ui.textSm}
                >
                  수정
                </button>
              )}
              {isDefault && (
                <button
                  type="button"
                  onClick={() => (shopOff ? store.enableRule(card.id) : removeCard(card.id))}
                  title={onToggleOff && !shopOff ? "매장 설정에서도 꺼져요. 다음 근무표에도 적용돼요" : undefined}
                  className={ui.textSm}
                >
                  {shopOff ? "다시 켜기" : "매장 조건에서 끄기"}
                </button>
              )}
            </>
          )}
        </div>
      </div>
      {confirmDelete && (
        <Dialog
          title={`${presetName(card)} 삭제`}
          onClose={() => setConfirmDelete(false)}
          secondary={{ label: "취소", onClick: () => setConfirmDelete(false) }}
          primary={{
            label: "삭제",
            onClick: () => {
              setConfirmDelete(false);
              removeCard(card.id);
            },
          }}
          danger
        >
          {isRule ? "이 규칙을 매장 조건에서 지울까요? 되돌릴 수 없어요." : "이 요청을 지울까요? 되돌릴 수 없어요."}
        </Dialog>
      )}
    </article>
  );
}
