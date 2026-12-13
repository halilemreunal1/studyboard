import { FormEvent, useCallback, useEffect, useMemo, useState } from "react";
import { InteractionRequiredAuthError } from "@azure/msal-browser";
import { useIsAuthenticated, useMsal } from "@azure/msal-react";

import { trackCreateStudyItem } from "./analytics";
import {
  StudyItem,
  createItem,
  deleteFile,
  deleteItem,
  getFileDownloadUrl,
  listItems,
  uploadFileToS3,
} from "./api";
import { appConfig } from "./config";
import { loginRequest } from "./msalConfig";

function formatBytes(bytes?: number | null): string {
  if (!bytes || bytes <= 0) return "-";
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(2)} MB`;
}

export default function App() {
  const { instance, accounts } = useMsal();
  const isAuthenticated = useIsAuthenticated();
  const activeAccount = accounts[0] || null;

  const [items, setItems] = useState<StudyItem[]>([]);
  const [loading, setLoading] = useState(false);
  const [submitting, setSubmitting] = useState(false);
  const [uploadingId, setUploadingId] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  const [title, setTitle] = useState("");
  const [course, setCourse] = useState("");
  const [dueDate, setDueDate] = useState("");
  const [notes, setNotes] = useState("");

  const getAccessToken = useCallback(async (): Promise<string> => {
    if (!activeAccount) {
      throw new Error("Aktif Microsoft oturumu bulunamadi.");
    }
    try {
      const result = await instance.acquireTokenSilent({
        ...loginRequest,
        account: activeAccount,
      });
      return result.idToken;
    } catch (err) {
      if (err instanceof InteractionRequiredAuthError) {
        const result = await instance.acquireTokenPopup(loginRequest);
        return result.idToken;
      }
      throw err;
    }
  }, [activeAccount, instance]);

  const fetchItems = useCallback(async () => {
    if (!isAuthenticated || !activeAccount) return;
    setLoading(true);
    setError(null);
    try {
      const token = await getAccessToken();
      const data = await listItems(token);
      setItems(data);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Gorevler yuklenemedi.");
    } finally {
      setLoading(false);
    }
  }, [activeAccount, getAccessToken, isAuthenticated]);

  useEffect(() => {
    if (isAuthenticated && activeAccount) {
      fetchItems();
    } else {
      setItems([]);
    }
  }, [isAuthenticated, activeAccount, fetchItems]);

  const hasPendingUploadedFile = useMemo(
    () => items.some((i) => i.files.some((f) => f.status === "pending")),
    [items]
  );

  useEffect(() => {
    if (!isAuthenticated || !hasPendingUploadedFile) return;
    const timer = window.setInterval(() => {
      fetchItems();
    }, 3000);
    return () => window.clearInterval(timer);
  }, [isAuthenticated, hasPendingUploadedFile, fetchItems]);

  const handleLogin = async () => {
    setError(null);
    try {
      await instance.loginPopup(loginRequest);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Giris yapilamadi.");
    }
  };

  const handleLogout = async () => {
    await instance.logoutPopup();
  };

  const handleCreate = async (e: FormEvent) => {
    e.preventDefault();
    if (!title.trim() || !course.trim()) return;
    setSubmitting(true);
    setError(null);
    try {
      const token = await getAccessToken();
      const created = await createItem(token, {
        title: title.trim(),
        course: course.trim(),
        due_date: dueDate || null,
        notes: notes.trim(),
      });
      trackCreateStudyItem(course.trim(), Boolean(dueDate));
      setItems((prev) => [created, ...prev]);
      setTitle("");
      setCourse("");
      setDueDate("");
      setNotes("");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Gorev olusturulamadi.");
    } finally {
      setSubmitting(false);
    }
  };

  const handleUpload = async (itemId: string, fileList: FileList | null) => {
    if (!fileList || fileList.length === 0) return;
    setUploadingId(itemId);
    setError(null);
    try {
      const token = await getAccessToken();
      for (const file of Array.from(fileList)) {
        await uploadFileToS3(token, itemId, file);
      }
      await fetchItems();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Dosya yuklenemedi.");
    } finally {
      setUploadingId(null);
    }
  };

  const handleDownloadFile = async (itemId: string, fileId: string) => {
    setError(null);
    try {
      const token = await getAccessToken();
      const { download_url } = await getFileDownloadUrl(token, itemId, fileId);
      window.open(download_url, "_blank", "noopener,noreferrer");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Indirme baglantisi alinamadi.");
    }
  };

  const handleDeleteFile = async (itemId: string, fileId: string) => {
    setError(null);
    try {
      const token = await getAccessToken();
      await deleteFile(token, itemId, fileId);
      await fetchItems();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Dosya silinemedi.");
    }
  };

  const handleDelete = async (itemId: string) => {
    setError(null);
    try {
      const token = await getAccessToken();
      await deleteItem(token, itemId);
      setItems((prev) => prev.filter((item) => item.item_id !== itemId));
    } catch (err) {
      setError(err instanceof Error ? err.message : "Gorev silinemedi.");
    }
  };

  const pendingCount = items.filter((i) => i.status === "pending").length;
  const readyCount = items.filter((i) => i.status === "processed").length;

  return (
    <div className="page">
      <header className="header">
        <div>
          <h1 className="brand">StudyBoard</h1>
          <p className="subtitle">Coklu Bulut Ders Calisma Planlayici (Azure + AWS)</p>
        </div>
        <div className="auth-box">
          {isAuthenticated && activeAccount ? (
            <>
              <div className="user-meta">
                <strong>{activeAccount.name || "Kullanici"}</strong>
                <span>{activeAccount.username}</span>
              </div>
              <button className="btn btn-secondary" onClick={handleLogout}>
                Cikis Yap
              </button>
            </>
          ) : (
            <button
              className="btn btn-primary"
              onClick={handleLogin}
              disabled={!appConfig.entraClientId}
            >
              Microsoft ile Giris Yap
            </button>
          )}
        </div>
      </header>

      {error && (
        <div className="alert" role="alert">
          {error}
        </div>
      )}

      {!isAuthenticated ? (
        <main className="hero-card">
          <h2>Ders gorevlerini ve notlarini tek panoda yonet</h2>
          <p>
            Microsoft Entra ID ile giris yap, ders gorevi ekle ve ders notu/PDF yukle.
            Private S3 uzerine yuklenen dosyalar AWS Lambda tarafindan otomatik islenip
            durumlari <strong>Bekliyor</strong> &rarr; <strong>Hazir</strong> olarak guncellenir.
          </p>
          {!appConfig.entraClientId ? (
            <p className="muted">
              VITE_ENTRA_CLIENT_ID henuz yapilandirilmamis. Terraform deploy sonrasi aktif olacaktir.
            </p>
          ) : (
            <button className="btn btn-primary" onClick={handleLogin}>
              Microsoft Hesabiyla Basla
            </button>
          )}
        </main>
      ) : (
        <main className="main-grid">
          <section className="stats-row">
            <div className="stat-card">
              <span className="stat-label">Toplam Gorev</span>
              <strong className="stat-value">{items.length}</strong>
            </div>
            <div className="stat-card">
              <span className="stat-label">Bekliyor</span>
              <strong className="stat-value stat-pending">{pendingCount}</strong>
            </div>
            <div className="stat-card">
              <span className="stat-label">Hazir</span>
              <strong className="stat-value stat-ready">{readyCount}</strong>
            </div>
          </section>

          <section className="card">
            <h2>Yeni Ders Gorevi Ekle</h2>
            <form className="form" onSubmit={handleCreate}>
              <div className="form-row">
                <label>
                  Gorev Basligi *
                  <input
                    type="text"
                    required
                    value={title}
                    onChange={(e) => setTitle(e.target.value)}
                    placeholder="Orn: Bulut Mimarisi Vize Ozeti"
                  />
                </label>
                <label>
                  Ders *
                  <input
                    type="text"
                    required
                    value={course}
                    onChange={(e) => setCourse(e.target.value)}
                    placeholder="Orn: COMP401"
                  />
                </label>
                <label>
                  Teslim / Sinav Tarihi
                  <input
                    type="date"
                    value={dueDate}
                    onChange={(e) => setDueDate(e.target.value)}
                  />
                </label>
              </div>
              <label>
                Notlar
                <textarea
                  rows={2}
                  value={notes}
                  onChange={(e) => setNotes(e.target.value)}
                  placeholder="Calisilacak konular veya kisa notlar..."
                />
              </label>
              <div className="form-actions">
                <button className="btn btn-primary" type="submit" disabled={submitting}>
                  {submitting ? "Ekleniyor..." : "Gorev Ekle"}
                </button>
              </div>
            </form>
          </section>

          <section className="card">
            <div className="list-header">
              <h2>Ders Gorevleri</h2>
              <button className="btn btn-secondary" onClick={fetchItems} disabled={loading}>
                {loading ? "Yenileniyor..." : "Yenile"}
              </button>
            </div>

            {items.length === 0 ? (
              <p className="muted">Henuz ders gorevi eklenmedi. Yukaridan ilk gorevini olusturabilirsin.</p>
            ) : (
              <ul className="item-list">
                {items.map((item) => {
                  const isReady = item.status === "processed";
                  return (
                    <li key={item.item_id} className="item-card">
                      <div className="item-top">
                        <div>
                          <span className="course-tag">{item.course}</span>
                          <h3>{item.title}</h3>
                          {item.due_date && <p className="meta">Tarih: {item.due_date}</p>}
                          {item.notes && <p className="notes">{item.notes}</p>}
                        </div>
                        <span className={`badge ${isReady ? "badge-ready" : "badge-pending"}`}>
                          {isReady ? "Hazir" : "Bekliyor"}
                        </span>
                      </div>

                      <div className="files-section">
                        {item.files.length === 0 ? (
                          <span className="muted">Henuz dosya yuklenmedi</span>
                        ) : (
                          <ul className="file-list">
                            {item.files.map((f) => {
                              const fileReady = f.status === "processed";
                              return (
                                <li key={f.file_id} className="file-row">
                                  <div className="file-info">
                                    <strong>{f.file_name}</strong>
                                    <span>
                                      {formatBytes(f.file_size)} &middot; {f.content_type || "dosya"}
                                    </span>
                                  </div>
                                  <div className="file-row-actions">
                                    <span
                                      className={`badge badge-sm ${
                                        fileReady ? "badge-ready" : "badge-pending"
                                      }`}
                                    >
                                      {fileReady ? "Hazir" : "Bekliyor"}
                                    </span>
                                    <button
                                      className="btn btn-secondary btn-sm"
                                      onClick={() => handleDownloadFile(item.item_id, f.file_id)}
                                    >
                                      Indir
                                    </button>
                                    <button
                                      className="btn btn-danger btn-sm"
                                      onClick={() => handleDeleteFile(item.item_id, f.file_id)}
                                    >
                                      Dosyayi Sil
                                    </button>
                                  </div>
                                </li>
                              );
                            })}
                          </ul>
                        )}
                      </div>

                      <div className="item-footer">
                        <span className="muted">
                          {item.files.length} dosya bagli (gorev silinirse tumu S3&apos;ten silinir)
                        </span>

                        <div className="item-actions">
                          <label className="btn btn-secondary file-btn">
                            {uploadingId === item.item_id ? "Yukleniyor..." : "Dosya Ekle"}
                            <input
                              type="file"
                              multiple
                              accept=".pdf,.txt,.md,.png,.jpg,.jpeg,.docx"
                              disabled={uploadingId === item.item_id}
                              onChange={(e) => {
                                const selected = e.target.files;
                                handleUpload(item.item_id, selected);
                                e.target.value = "";
                              }}
                            />
                          </label>

                          <button
                            className="btn btn-danger"
                            onClick={() => handleDelete(item.item_id)}
                          >
                            Gorevi Sil
                          </button>
                        </div>
                      </div>
                    </li>
                  );
                })}
              </ul>
            )}
          </section>
        </main>
      )}
    </div>
  );
}
