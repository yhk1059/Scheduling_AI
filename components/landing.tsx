import type { ReactNode } from "react";

import Link from "next/link";

import { Mark } from "@/components/Wordmark";
import { PRODUCT_NAME } from "@/lib/product";

// 랜딩(/)과 만든 방식(/how)이 같이 쓰는 레이아웃·문구 조각.

// 저장소를 옮기면 이 한 줄만 바꾼다.
export const REPO_URL = "https://github.com/yhk1059/Scheduling_AI";

export const container = "mx-auto w-full max-w-[1200px] px-5 lg:px-14";
export const section = "border-t border-line py-16 lg:py-28";
const sectionTitle = "text-[32px] leading-[1.15] lg:text-[40px] font-bold tracking-[-0.04em] text-ink";
const lead = "max-w-[640px] text-base leading-relaxed text-body";
export const body = "text-sm leading-relaxed text-body";

/** 랜딩 아이브로우. "01 · 사용 방법"이면 번호만 mono로 두고 한글은 본문 글꼴로 쓴다(고정폭 한글은 자간이 벌어진다). */
export function Eyebrow({ children }: { children: string }) {
  const [num, ...rest] = children.split(" · ");
  return (
    <p className="text-xs font-semibold tracking-[0.02em] text-accent">
      {rest.length > 0 ? (
        <>
          <span className="font-mono">{num}</span> · {rest.join(" · ")}
        </>
      ) : (
        children
      )}
    </p>
  );
}

/** wide: 설명을 데스크톱에서 한 줄로 편다(640px 제한을 푼다). */
export function SectionHead({ eyebrow, title, wide = false, children }: { eyebrow: string; title: string; wide?: boolean; children: ReactNode }) {
  return (
    <div className="flex flex-col gap-3">
      <Eyebrow>{eyebrow}</Eyebrow>
      <h2 className={sectionTitle}>{title}</h2>
      <p className={`${lead} ${wide ? "lg:max-w-none" : ""}`}>{children}</p>
    </div>
  );
}

export function LandingFooter() {
  const link = "-my-3 inline-flex h-10 items-center hover:text-ink";
  return (
    <footer>
      <div className={`${container} flex flex-col gap-3 py-8 text-xs font-medium text-muted lg:flex-row lg:items-center lg:justify-between`}>
        <span className="flex items-center gap-2">
          <Mark size={18} tone="muted" />
          {PRODUCT_NAME}
        </span>
        <span className="flex items-center gap-4">
          <Link href="/privacy" className={link}>
            개인정보처리방침
          </Link>
          <Link href="/how" className={link}>
            만든 방식
          </Link>
          <a href={REPO_URL} className={link}>
            GitHub
          </a>
        </span>
      </div>
    </footer>
  );
}
