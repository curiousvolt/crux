export type Status = "passed" | "current" | "locked";
export interface CourseCard { slug: string; title: string; summary: string; language: string | null; added: string; track: string; level: string; checked_against: string[]; parts: { title: string; from: number; hours?: number }[]; stages_total: number; stages_passed: number; enrolled: boolean }
export interface StageRow { n: number; id: string; title: string; summary: string; status: Status; attempts: number }
export interface Course extends Omit<CourseCard, "stages_total" | "stages_passed"> { enrolled: boolean; solution_dir: string | null; editor: boolean; future: string; stages: StageRow[] }
export interface Result { stage: string; passed: boolean; message?: string; expected?: string | null; actual?: string | null; duration_ms?: number; error?: boolean; needs_record?: boolean; measures?: Measure[] }
export interface Measure { name: string; value: number; unit: string; floor: number | null; limit: number | null; at_least: number | null }
export interface Stage extends StageRow {
  lesson: string | null; reading: { title: string; url: string; where: string }[]; command: string;
  hint_available: boolean; hint_after: number; solution_available: boolean; solution_after: number; last_result: Result | null;
}
export interface TestResponse { results: Result[]; regression: boolean; unlocked: string | null; stage?: Stage }
