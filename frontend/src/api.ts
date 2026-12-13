import { appConfig } from "./config";

export interface StudyFile {
  file_id: string;
  file_key: string;
  file_name: string;
  content_type?: string | null;
  file_size?: number | null;
  status: "pending" | "processed";
  uploaded_at?: string | null;
  processed_at?: string | null;
}

export interface StudyItem {
  user_id: string;
  item_id: string;
  title: string;
  course: string;
  due_date?: string | null;
  notes: string;
  status: "pending" | "processed";
  files: StudyFile[];
  created_at: string;
  updated_at: string;
  processed_at?: string | null;
}

export interface CreateItemPayload {
  title: string;
  course: string;
  due_date?: string | null;
  notes?: string;
}

async function apiFetch<T>(path: string, token: string, init?: RequestInit): Promise<T> {
  const res = await fetch(`${appConfig.apiBaseUrl}${path}`, {
    ...init,
    headers: {
      Authorization: `Bearer ${token}`,
      "Content-Type": "application/json",
      ...(init?.headers || {}),
    },
  });

  if (!res.ok) {
    let detail = `HTTP ${res.status}`;
    try {
      const errBody = await res.json();
      if (errBody?.detail) {
        detail = String(errBody.detail);
      }
    } catch {
      // ignore non-JSON error body
    }
    throw new Error(detail);
  }

  if (res.status === 204) {
    return undefined as T;
  }
  return (await res.json()) as T;
}

export function listItems(token: string): Promise<StudyItem[]> {
  return apiFetch<StudyItem[]>("/api/items", token);
}

export function createItem(token: string, payload: CreateItemPayload): Promise<StudyItem> {
  return apiFetch<StudyItem>("/api/items", token, {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export function deleteItem(token: string, itemId: string): Promise<void> {
  return apiFetch<void>(`/api/items/${encodeURIComponent(itemId)}`, token, {
    method: "DELETE",
  });
}

export async function uploadFileToS3(
  token: string,
  itemId: string,
  file: File
): Promise<void> {
  const contentType = file.type || "application/pdf";
  const { upload_url } = await apiFetch<{
    file_id: string;
    upload_url: string;
    file_key: string;
    expires_in: number;
  }>(`/api/items/${encodeURIComponent(itemId)}/upload-url`, token, {
    method: "POST",
    body: JSON.stringify({
      file_name: file.name,
      content_type: contentType,
    }),
  });

  const s3Res = await fetch(upload_url, {
    method: "PUT",
    headers: {
      "Content-Type": contentType,
    },
    body: file,
  });

  if (!s3Res.ok) {
    throw new Error(`S3 yukleme hatasi: HTTP ${s3Res.status}`);
  }
}

export async function getFileDownloadUrl(
  token: string,
  itemId: string,
  fileId: string
): Promise<{ download_url: string; file_name: string }> {
  return apiFetch<{ download_url: string; file_name: string }>(
    `/api/items/${encodeURIComponent(itemId)}/files/${encodeURIComponent(fileId)}/download-url`,
    token
  );
}

export function deleteFile(token: string, itemId: string, fileId: string): Promise<void> {
  return apiFetch<void>(
    `/api/items/${encodeURIComponent(itemId)}/files/${encodeURIComponent(fileId)}`,
    token,
    { method: "DELETE" }
  );
}
