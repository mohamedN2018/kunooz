// POST عبر fetch مع CSRF: لا يُعتبر ناجحاً إلا إن ردّ السيرفر JSON فيه success === true.
// جلسة منتهية (تحويل لصفحة الدخول / HTML بدل JSON) = خطأ برسالة واضحة.
import { csrfToken } from './dom';

export type AjaxData<T> = T & { success?: boolean; error?: string; message?: string };
export interface AjaxResult<T> { ok: boolean; data: AjaxData<T>; error: string }

export async function postForm<T = Record<string, unknown>>(url: string, body: FormData): Promise<AjaxResult<T>> {
  const empty = {} as AjaxData<T>;
  try {
    const res = await fetch(url, {
      method: 'POST', body, credentials: 'same-origin',
      headers: { 'X-CSRFToken': csrfToken(), 'X-Requested-With': 'XMLHttpRequest', Accept: 'application/json' },
    });
    const type = res.headers.get('content-type') || '';
    if (res.redirected || !type.includes('application/json')) {
      return { ok: false, data: empty, error: 'انتهت الجلسة أو تعذّر الاتصال. أعد تحميل الصفحة وسجّل الدخول.' };
    }
    const data = (await res.json()) as AjaxData<T>;
    if (!res.ok || data.success !== true) return { ok: false, data, error: data.error || 'تعذّر تنفيذ الإجراء' };
    return { ok: true, data, error: '' };
  } catch {
    return { ok: false, data: empty, error: 'تعذّر الاتصال بالخادم' };
  }
}

export interface PostPayload {
  id: number; status: string; status_key: string; status_label: string; is_scheduled: boolean;
  publish_date: string | null; publish_local: string; publish_display: string;
}
