// docs/BROWSER_TEST_SCENARIOS.md S21. Next 리라이트를 거쳐 로그인 확인과 본문 검사 순서를 검증한다.
import { expect, test } from "@playwright/test";

import sample from "../lib/samples/shop-12.json";
import type { ErrorBody, ScheduleRequest } from "../lib/types.gen";
import { accessToken } from "./test-helpers";

// 요청 헤더에 담긴 테스트 계정 토큰을 추적 파일에 남기지 않는다.
test.use({ trace: "off" });

test("S21. LLM 엔드포인트 로그인 확인", async ({ request }) => {
  const token = await accessToken();
  const invalidToken = "not-a-real-token";
  const oversized = { text: "가".repeat(1001) };
  const rejectedRequests = [
    { name: "토큰 없는 번역", endpoint: "translate", data: {} },
    { name: "토큰 없는 설명", endpoint: "explain", data: {} },
    { name: "토큰 없는 1001자 번역", endpoint: "translate", data: oversized },
    { name: "틀린 토큰으로 번역", endpoint: "translate", data: {}, headers: { Authorization: `Bearer ${invalidToken}` } },
  ];
  for (const { name, endpoint, data, headers } of rejectedRequests) {
    await test.step(name, async () => {
      const response = await request.post(`/api/py/${endpoint}`, { data, headers });
      expect(response.status()).toBe(401);
      const body = await response.text();
      expect([invalidToken, token].some((value) => body.includes(value)), "401 본문에 토큰이 없어야 해요").toBe(false);
      const { error } = JSON.parse(body) as ErrorBody;
      expect(error.code).toBe("UNAUTHORIZED");
      expect(error.request_id).toMatch(/\S/);
    });
  }

  await test.step("테스트 계정 토큰으로 1001자 번역", async () => {
    const response = await request.post("/api/py/translate", {
      data: oversized,
      headers: { Authorization: `Bearer ${token}` },
    }).catch(() => {
      // Playwright의 요청 실패 로그에는 인증 헤더가 포함될 수 있다.
      throw new Error("테스트 계정으로 보낸 번역 요청의 응답을 받지 못했어요");
    });
    expect(response.status()).toBe(413);
    expect(((await response.json()) as ErrorBody).error.code).toBe("PAYLOAD_TOO_LARGE");
  });

  await test.step("토큰 없이 근무표 만들기", async () => {
    const [firstShift, ...otherShifts] = sample.config.shifts;
    const data: ScheduleRequest = {
      config: { shifts: [firstShift, ...otherShifts] },
      employees: [sample.employees[0]],
      period: { ...sample.period, length: 7 },
      holidays: [],
      constraints: [],
      input_version: sample.input_version,
    };
    const response = await request.post("/api/py/solve", { data });
    expect(response.status()).toBe(200);
    expect((await response.json()).status).toBe("ok");
  });
});
