// Sınav takvimi API istemcisi (backend apps/sinav views_calendar — F6).
// OYS sinav-islemleri api.ts takvim bölümünden UYARLA: auth katmanı yok
// (X-KS-Token authsuz istemci), `school_year` alanı dönem üzerinden okunur,
// onay damgası approved_by_name olarak döner (B12). Kod birlikleri backend
// TextChoices ile birebir; grid hücre anahtarı "tarih|saat|seviye" sözleşmesi
// FE + PDF ortaktır (CLAUDE.md §3 emsali — değiştirme).

import { api } from "../../lib/api";
import { dosyaAdi } from "../../lib/download";
import { formatDate } from "../../lib/format";
import type { Paginated } from "../../lib/pagination";
// Katılımcı tipi oturum modülünün kod birliğidir (LEVEL | SECTIONS — TB7);
// takvim girdisi AYNI birliği kullanır, ikinci bir tanım açılmaz.
import type { ParticipantTypeCode } from "../oturumlar/api";

export type { Paginated, ParticipantTypeCode };

export type ExamCalendarStatusCode = "DRAFT" | "SUBMITTED" | "APPROVED";
export type ExamKindCode = "WRITTEN" | "PRACTICE";
export type ExamTrackStatusCode = "DONE" | "NOT_APPLICABLE";
/** Sınavı hazırlayan/yapan makam — backend ExamAuthority ile birebir. */
export type ExamAuthorityCode = "SCHOOL" | "MINISTRY" | "PROVINCIAL" | "DISTRICT";

export const CALENDAR_STATUS_TR: Record<ExamCalendarStatusCode, string> = {
  DRAFT: "Taslak",
  SUBMITTED: "Onaya Sunuldu",
  APPROVED: "Onaylandı",
};

export const EXAM_AUTHORITY_TR: Record<ExamAuthorityCode, string> = {
  SCHOOL: "Okul",
  MINISTRY: "Bakanlık",
  PROVINCIAL: "İl MEM",
  DISTRICT: "İlçe MEM",
};

/** Izgara hücresi dar — rozet kısaltması ("Okul" rozeti hiç basılmaz). */
export const EXAM_AUTHORITY_SHORT_TR: Record<ExamAuthorityCode, string> = {
  SCHOOL: "",
  MINISTRY: "BAK",
  PROVINCIAL: "İL",
  DISTRICT: "İLÇE",
};

/**
 * Önerilen sınav haftaları (19.09.2026): Bakanlığın o yıl ilan ettiği tarihler
 * (`official`), ilan yoksa programın tahmini. VARSAYILANDIR, kısıt değil —
 * takvim tarihleri her zaman düzenlenebilir.
 */
/** Bakanlığın ülke geneli ortak yazılı sınavı ve takvimdeki durumu (19.09.2026). */
export interface NationalExamRow {
  level: number;
  level_label: string;
  course_name: string;
  /** Bakanlık takvimindeki gün (ISO). */
  date: string;
  weekday_label: string;
  /** Dayanak: yazının tarihi, sayısı ve eki. */
  source: string;
  /** Kılavuzda yayımlanan sınav saati ("10:30-11:10"); yayımlanmadıysa boş. */
  official_time: string;
  /** Saatin dayanağı; saat yoksa boş. */
  time_source: string;
  /** Girdinin takvimdeki günü (ISO) — saati farklı olan satırı söylemek için. */
  entry_date: string | null;
  course_id: number | null;
  entry_id: number | null;
  period_no: number | null;
  /** placed: resmî gününde (saati yayımlandıysa saatinde) · pending: uygulanmadı · missing_course: ders havuzda yok. */
  status: "placed" | "pending" | "missing_course";
}

export interface NationalExamApplyResult {
  placed: string[];
  unchanged: string[];
  skipped: string[];
}

/**
 * OYSS uygulama takviminin okuldaki karşılığı (22.10.2026): Bakanlık okul geneli
 * ortak yazılı sınavın GÜNÜNÜ ve ders saatini verir; sınav okul sınavı kalır.
 */
export interface OyssExamRow {
  level: number;
  level_label: string;
  /** Bakanlık takvimindeki ders adı. */
  course_name: string;
  /** Ders havuzundaki karşılığı ("Seçmeli Matematik", "Birinci Yabancı Dil"); yoksa boş. */
  pool_course_name: string;
  /** Bakanlık takvimindeki gün (ISO). */
  date: string;
  weekday_label: string;
  /** Takvimin verdiği ders saati (karşılığı olmayan satırda null). */
  period_no: number | null;
  course_id: number | null;
  entry_id: number | null;
  /** Girdinin takvimdeki yeri (idareci saati değiştirmiş olabilir). */
  entry_date: string | null;
  entry_period_no: number | null;
  /**
   * placed: resmî gününde · pending: uygulanmadı ya da başka günde ·
   * missing_course: ders havuzunda o sınıf düzeyinde karşılığı yok ·
   * needs_pool: seçmeli ders takvim havuzunda yok.
   */
  status: "placed" | "pending" | "missing_course" | "needs_pool";
}

export interface OyssInfo {
  /** Dayanak: Bakanlığın uygulama takvimi. */
  source: string;
  duration_minutes: number;
  makeup_start: string;
  makeup_end: string;
  /** Bandın açıklama satırları — kural metni sunucudadır, ön yüz kopya kural yazmaz. */
  notes: string[];
  /** Okul OYSS ayarlarını varsayılandan değiştirmiş mi (19.12.2026). */
  customized?: boolean;
}

/** Takvim sayfasının Bakanlık bandı: ülke geneli sınavlar + OYSS uygulama takvimi. */
export interface MinistryExamsPlan {
  exams: NationalExamRow[];
  oyss?: OyssExamRow[];
  /** O tur için OYSS takvimi yayımlanmadıysa null. */
  oyss_info?: OyssInfo | null;
}

export interface MinistryExamsApplyResponse extends MinistryExamsPlan {
  result: NationalExamApplyResult;
  oyss_result?: NationalExamApplyResult;
}

/** OYSS ayarları penceresinin bir satırı: Bakanlığın dersi × sınıf düzeyi. */
export interface OyssSettingsRow {
  /** Kayıt anahtarı — sunucu üretir, ön yüz olduğu gibi geri gönderir. */
  key: string;
  level: number;
  level_label: string;
  /** Bakanlık takvimindeki ders adı. */
  course_name: string;
  /** Programın kendiliğinden eşleştirdiği havuz dersi; yoksa null / boş. */
  default_course_id: number | null;
  default_course_name: string;
  /** Okulun seçimi: null = kendiliğinden, 0 = bu okulda OYSS uygulanmaz, >0 = havuz dersi. */
  course_id: number | null;
  /** O sınıf düzeyinde okutulan yazılı sınavlı dersler. */
  options: { id: number; name: string }[];
}

/** Okulun OYSS ayarları (19.12.2026): ders saatleri + ders eşleşmeleri. */
export interface OyssSettings {
  single_period: number;
  double_periods: number[];
  /** Bakanlık takviminin kuralı — "varsayılana dön" bunlara çeker. */
  default_single_period: number;
  default_double_periods: number[];
  period_options: number[];
  rows: OyssSettingsRow[];
}

export interface OyssSettingsInput {
  single_period: number;
  double_periods: number[];
  /** Anahtar → null (kendiliğinden) | 0 (uygulanmaz) | havuz dersi kimliği. */
  courses: Record<string, number | null>;
}

export interface DefaultWindow {
  start_date: string;
  end_date: string;
  /** Dayanak: yazının tarihi ve sayısı ya da Yönetmelik maddesi. */
  source: string;
  official: boolean;
}

export interface ExamCalendar {
  id: number;
  school_year_name: string;
  semester: number;
  semester_name: string;
  round: number;
  name: string;
  start_date: string;
  end_date: string;
  /** 3. sınavda null (tarihleri idareci girer). */
  default_window: DefaultWindow | null;
  status: ExamCalendarStatusCode;
  description_text: string;
  footnote_text: string;
  /** Evrakta ders saatinin yanına zaman basılsın mı (takvim başına ayar). */
  print_period_times: boolean;
  signatory_departments: number[];
  signatory_department_names: string[];
  submitted_at: string | null;
  approved_by_name: string;
  approved_at: string | null;
}

/**
 * İndirilen takvim PDF'inin adı: belge adı + takvim adı + sınav haftasının
 * başlangıç tarihi (docs/sozluk.md §3). Eski ad `sinav_takvimi_4.pdf` masaüstünde
 * hangi döneme ait olduğunu söylemiyordu. Takvim adı zaten "… Sınav Takvimi"
 * diye bitiyorsa belge adı YİNELENMEZ (ön tanımlı adların hepsi böyledir).
 */
export function calendarPdfFileName(calendar: Pick<ExamCalendar, "name" | "start_date">): string {
  const belgeAdi = "Sınav Takvimi";
  const adZatenTasiyor = calendar.name
    .toLocaleLowerCase("tr")
    .includes(belgeAdi.toLocaleLowerCase("tr"));
  return dosyaAdi(
    [adZatenTasiyor ? null : belgeAdi, calendar.name, formatDate(calendar.start_date)],
    "pdf",
  );
}

export interface ExamCalendarEntryRow {
  id: number;
  calendar: number;
  course: number;
  course_name: string;
  level: number;
  exam_kind: ExamKindCode;
  is_butterfly: boolean;
  authority: ExamAuthorityCode;
  /** Katılımcı kapsamı: seviye geneli mi, seçilen şubeler mi (CLAUDE.md §3). */
  participant_type: ParticipantTypeCode;
  /** SECTIONS kapsamında somut şube pk'leri — küme kimliği ASLA yazılmaz. */
  section_ids: number[];
  /**
   * Backend'in kapsam etiketi ("Sınıf düzeyinin tamamı" / "3 şube"). Arayüz bunu
   * BASMAZ: metni `okul/SubeKapsamSecici.katilimciOzeti` tip + şube sayısından
   * üretir (tek kaynak); alan takvim PDF'i ve dış tüketiciler içindir.
   */
  participant_label: string;
  /** Kapsam ders havuzundaki tanımdan farklı mı (bilinçli istisna rozeti). */
  scope_differs_from_catalog: boolean;
  placed_date: string | null;
  period_no: number | null;
  /** Sabitlenmiş girdiyi otomatik yerleştirme yerinden oynatmaz. */
  is_pinned: boolean;
  session: number | null;
  note: string;
}

export interface CalendarGridLevel {
  value: number;
  label: string;
  /** Sütun başlığı için hazır görüntü etiketi ("9. Sınıf" / "Hazırlık"). */
  display_label: string;
  student_count: number;
}

export interface CalendarGridPeriod {
  no: number;
  name: string;
  start: string;
  /** Ayarlarda sınava açık işaretlenmiş saat mi (otomatik yerleştirme buraya bakar). */
  is_exam_period: boolean;
}

export interface CalendarGridCell {
  entry_id: number;
  course_id: number;
  course_name: string;
  level: number;
  exam_kind: ExamKindCode;
  is_butterfly: boolean;
  authority: ExamAuthorityCode;
  // Hücre anahtarı biçimi sabittir, sözlüğe alan eklenebilir (CLAUDE.md §3):
  // kapsam bilgisi havuz tablosu ile ızgarada AYNI kaynaktan okunur.
  participant_type: ParticipantTypeCode;
  section_ids: number[];
  participant_label: string;
  session_id: number | null;
  note: string;
  is_pinned: boolean;
}

export interface CalendarGridDay {
  date: string;
  is_weekend: boolean;
  weekday: number;
}

export interface CalendarGrid {
  calendar: {
    id: number;
    name: string;
    status: ExamCalendarStatusCode;
    start_date: string;
    end_date: string;
  };
  levels: CalendarGridLevel[];
  periods: CalendarGridPeriod[];
  days: CalendarGridDay[];
  cells: Record<string, CalendarGridCell[]>;
  unplaced: CalendarGridCell[];
  errors: string[];
  warnings: string[];
}

/** Otomatik yerleştirme kipi: yalnız boşları doldur / sabitler hariç yeniden dağıt. */
export type AutoPlaceMode = "FILL" | "REDISTRIBUTE";

export interface AutoPlacedRow {
  entry_id: number;
  course_name: string;
  level: number;
  date: string;
  period_no: number;
}

export interface AutoSkippedRow {
  entry_id: number;
  course_name: string;
  level: number;
  reason: string;
}

/** Otomatik yerleştirme raporu — yerleşenler, atlananlar (gerekçeli), uyarılar. */
export interface AutoPlaceResult {
  placed: AutoPlacedRow[];
  skipped: AutoSkippedRow[];
  warnings: string[];
  /** REDISTRIBUTE kipinde havuza geri alınan sabitlenmemiş girdi sayısı. */
  cleared: number;
}

/** Havuzu katalogdan doldurma sonucu (etiket listeleri + toplam çift). */
export interface FillPoolResult {
  created: string[];
  existed: string[];
  skipped: string[];
  total_pairs: number;
}

/**
 * Toplu havuz girdisi kalemi — seçmeli ders dialog'unun tek yazma birimi.
 * Ders alanı `course_id`'dir (tekil `addEntry` gövdesindeki `course` DEĞİL —
 * ikisi ayrı backend yüzeyi, karıştırma).
 */
export interface BulkEntryItem {
  course_id: number;
  level: number;
  participant_type: ParticipantTypeCode;
  section_ids: number[];
  exam_kind?: ExamKindCode;
  is_butterfly?: boolean;
  authority?: ExamAuthorityCode;
}

/** Toplu ekleme sonucu — fill-pool ile aynı şekil, `total_pairs` yok. */
export interface BulkEntriesResult {
  created: string[];
  existed: string[];
  skipped: string[];
}

export interface ElectivePoolCourse {
  id: number;
  name: string;
  /** O takvimde canlı YAZILI girdisi var mı (işaretli + kilitli gösterilir). */
  in_pool: boolean;
  /**
   * Ders havuzunda girilmiş şube kapsamı — diyalog kutuları bununla ÖN DOLAR
   * (kaynak Ders Havuzu ekranıdır, 03.09.2026). Boşsa kapsam tanımsızdır.
   */
  default_section_ids: number[];
  /**
   * e-Okul seçmeli raporuna göre bu sınıf düzeyinde bu yıl açılmadı (öğrencisi
   * yok). Gizlenmez, işaretlenir: idareci yine de seçebilir (19.09.2026).
   */
  not_offered?: boolean;
}

/** Seviye başına seçilebilir seçmeli dersler (ders adları backend'de TR sıralı). */
export interface ElectivePoolLevel {
  value: number;
  /** Izgara sütun başlığıyla aynı etiket ("9. Sınıf" / "Hazırlık"). */
  display_label: string;
  courses: ElectivePoolCourse[];
}

export interface ExamTrackItemRow {
  id: number;
  name: string;
  description: string;
  order: number;
  is_active: boolean;
}

export interface ExamTrackCell {
  item_id: number;
  status: ExamTrackStatusCode | null;
  note?: string;
  marked_by_name?: string;
  marked_at?: string;
}

export interface ExamTrackRow {
  entry_id: number;
  course_name: string;
  level: number;
  exam_kind: ExamKindCode;
  cells: ExamTrackCell[];
}

export interface ExamTrackMatrix {
  items: { id: number; name: string; description: string; order: number }[];
  rows: ExamTrackRow[];
}

export const examCalendarApi = {
  list: (params: { school_year?: number; semester?: number; status?: string } = {}) => {
    const qs = new URLSearchParams();
    if (params.school_year) qs.set("school_year", String(params.school_year));
    if (params.semester) qs.set("semester", String(params.semester));
    if (params.status) qs.set("status", params.status);
    const s = qs.toString();
    return api.get<Paginated<ExamCalendar>>(`/exam-calendars/${s ? `?${s}` : ""}`);
  },
  get: (id: number) => api.get<ExamCalendar>(`/exam-calendars/${id}/`),
  create: (payload: {
    semester: number;
    round: number;
    start_date: string;
    end_date: string;
    name?: string;
  }) => api.post<ExamCalendar>("/exam-calendars/", payload),
  update: (
    id: number,
    payload: Partial<{
      name: string;
      start_date: string;
      end_date: string;
      description_text: string;
      footnote_text: string;
      print_period_times: boolean;
      signatory_departments: number[];
    }>,
  ) => api.patch<ExamCalendar>(`/exam-calendars/${id}/`, payload),
  remove: (id: number) => api.del<void>(`/exam-calendars/${id}/`),
  generateDefaults: (schoolYearId?: number) =>
    api.post<{ created: ExamCalendar[] }>("/exam-calendars/generate-defaults/", {
      school_year_id: schoolYearId,
    }),
  /** Yeni takvimin ön tarihleri (dönem + tur); 3. sınavda `window: null`. */
  defaultWindow: (semester: number, round: number) =>
    api.get<{ window: DefaultWindow | null }>(
      `/exam-calendars/default-window/?semester=${semester}&round=${round}`,
    ),
  defaultDescription: () => api.get<{ text: string }>("/exam-calendars/default-description/"),
  defaultFootnote: () => api.get<{ text: string }>("/exam-calendars/default-footnote/"),
  fillPool: (id: number) => api.post<FillPoolResult>(`/exam-calendars/${id}/fill-pool/`, {}),
  /** Bakanlık bandı: ülke geneli sınavlar + OYSS uygulama takvimi (uç adı tarihsel). */
  nationalExams: (id: number) =>
    api.get<MinistryExamsPlan>(`/exam-calendars/${id}/national-exams/`),
  /** İkisini tek işlemde uygular (yalnız taslak takvimde). */
  applyNationalExams: (id: number) =>
    api.post<MinistryExamsApplyResponse>(`/exam-calendars/${id}/national-exams/`, {}),
  /** Okulun OYSS ayarları; satırlar takvimin dönem + turundaki OYSS sınavlarıdır. */
  oyssSettings: (id: number) => api.get<OyssSettings>(`/exam-calendars/${id}/oyss-settings/`),
  saveOyssSettings: (id: number, body: OyssSettingsInput) =>
    api.patch<OyssSettings>(`/exam-calendars/${id}/oyss-settings/`, body),
  entries: (id: number) =>
    api.get<{ results: ExamCalendarEntryRow[] }>(`/exam-calendars/${id}/entries/`),
  addEntry: (
    id: number,
    payload: {
      course: number;
      level: number;
      exam_kind?: ExamKindCode;
      is_butterfly?: boolean;
      authority?: ExamAuthorityCode;
      participant_type?: ParticipantTypeCode;
      section_ids?: number[];
    },
  ) => api.post<ExamCalendarEntryRow>(`/exam-calendars/${id}/entries/`, payload),
  /** Seçmeli ders seçimi TEK istekle yazılır (kalem başına savepoint backend'de). */
  bulkEntries: (id: number, items: BulkEntryItem[]) =>
    api.post<BulkEntriesResult>(`/exam-calendars/${id}/bulk-entries/`, { items }),
  // Uç `{"results": [...]}` zarfıyla döner (havuz listesiyle aynı kalıp);
  // tüketiciler düz dizi görür.
  electiveOptions: async (id: number): Promise<ElectivePoolLevel[]> => {
    const data = await api.get<{ results: ElectivePoolLevel[] }>(
      `/exam-calendars/${id}/elective-options/`,
    );
    return data.results ?? [];
  },
  grid: (id: number) => api.get<CalendarGrid>(`/exam-calendars/${id}/grid/`),
  participantPreview: (id: number) =>
    api.get<Record<string, { student_count: number; whole: boolean; groups: string[] }>>(
      `/exam-calendars/${id}/participant-preview/`,
    ),
  submit: (id: number) => api.post<ExamCalendar>(`/exam-calendars/${id}/submit/`, {}),
  approve: (id: number) => api.post<ExamCalendar>(`/exam-calendars/${id}/approve/`, {}),
  reopen: (id: number) => api.post<ExamCalendar>(`/exam-calendars/${id}/reopen/`, {}),
  pdfBlob: (id: number) => api.getBlob(`/exam-calendars/${id}/pdf/`),
  /**
   * Slottan oturum üretir. İkili eğitimde bir slot İKİ oturum verir (sabah +
   * öğleden sonra aynı ders saatinde farklı zamandır); `sessions` tümünü,
   * `session_id`/`name` ilkini taşır.
   */
  createSession: (id: number, payload: { date: string; period_no: number }) =>
    api.post<{
      sessions: { session_id: number; name: string }[];
      session_id: number;
      name: string;
    }>(`/exam-calendars/${id}/create-session/`, payload),
  track: (id: number) => api.get<ExamTrackMatrix>(`/exam-calendars/${id}/track/`),
  setTrackMark: (
    id: number,
    payload: {
      entry_id: number;
      item_id: number;
      status: ExamTrackStatusCode | null;
      note?: string;
    },
  ) => api.post<{ cell: ExamTrackCell }>(`/exam-calendars/${id}/track/mark/`, payload),
  patchEntry: (
    entryId: number,
    payload: Partial<{
      is_butterfly: boolean;
      exam_kind: ExamKindCode;
      authority: ExamAuthorityCode;
      note: string;
      participant_type: ParticipantTypeCode;
      section_ids: number[];
    }>,
  ) => api.patch<ExamCalendarEntryRow>(`/exam-calendar-entries/${entryId}/`, payload),
  removeEntry: (entryId: number) => api.del<void>(`/exam-calendar-entries/${entryId}/`),
  placeEntry: (entryId: number, payload: { date: string; period_no: number }) =>
    api.post<{ entry: ExamCalendarEntryRow; warnings: string[] }>(
      `/exam-calendar-entries/${entryId}/place/`,
      payload,
    ),
  unplaceEntry: (entryId: number) =>
    api.post<ExamCalendarEntryRow>(`/exam-calendar-entries/${entryId}/unplace/`, {}),
  pinEntry: (entryId: number, isPinned: boolean) =>
    api.post<ExamCalendarEntryRow>(`/exam-calendar-entries/${entryId}/pin/`, {
      is_pinned: isPinned,
    }),
  /**
   * Havuzda bekleyenleri kurallara uyarak ızgaraya dağıtır (F6 eki-2).
   * `fromLastDay`: Bakanlık yazısı md. 7 — sınavlar haftaların son gününden
   * başlanarak yerleştirilir (varsayılan); kapalıysa günlere dengeli yayar.
   */
  autoPlace: (id: number, mode: AutoPlaceMode, fromLastDay = true) =>
    api.post<AutoPlaceResult>(`/exam-calendars/${id}/auto-place/`, {
      mode,
      from_last_day: fromLastDay,
    }),
};

export const examTrackItemApi = {
  list: (includeInactive = false) =>
    api.get<Paginated<ExamTrackItemRow>>(
      `/exam-track-items/?limit=200${includeInactive ? "&include_inactive=true" : ""}`,
    ),
  create: (payload: { name: string; description?: string }) =>
    api.post<ExamTrackItemRow>("/exam-track-items/", payload),
  update: (
    id: number,
    payload: Partial<{ name: string; description: string; is_active: boolean }>,
  ) => api.patch<ExamTrackItemRow>(`/exam-track-items/${id}/`, payload),
  remove: (id: number) => api.del<void>(`/exam-track-items/${id}/`),
};
