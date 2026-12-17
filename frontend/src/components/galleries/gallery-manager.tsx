"use client";

import { Dialog } from "@base-ui/react/dialog";
import { AnimatePresence, motion, useReducedMotion } from "motion/react";
import { useEffect, useRef, useState } from "react";
import { RequestReference } from "@/components/generation/request-reference";
import { AttractionThumbnail, formatPhotoCountLabel, MissingPhotoPlaceholder, PhotoAttribution, ResponsiveThumbnailGrid } from "@/components/photography/photo-primitives";
import { PrimaryButton, SecondaryButton } from "@/components/ui/button";
import { ProvenanceBadge } from "@/components/ui/chips";
import { ConfirmationDialog, editorialToast, InlineAlert } from "@/components/ui/feedback";
import { MaterialIcon } from "@/components/ui/icon";
import { MAX_MANUAL_GALLERY_IMAGES } from "@/lib/api/guards";
import { JournalRequestError, recoveryMessage } from "@/lib/api/journal-client";
import type { PhotoRecord } from "@/lib/api/photo-records";
import { destinationName, geography, type AttractionPhotos } from "@/components/itinerary/journal-model";
import type { OpenPhotos } from "@/components/itinerary/journal-sections";
import { protectedPhotoIds, validateUpload, type GalleryWorkspace } from "./gallery-workspace";
import "./gallery-manager.css";

function errorMessage(error: unknown) {
  if (error instanceof JournalRequestError) {
    if (error.code === "gallery_creation_unconfirmed") return "Gallery creation could not be confirmed. Creating a replacement is blocked to avoid duplicates.";
    if (error.code === "upload_unconfirmed") return "The upload may have succeeded. Close this dialog and load the gallery before uploading again.";
    if (error.code === "gallery_capacity") return "This gallery already has eight traveller photographs.";
    if (error.code === "gallery_operation_pending") return "Wait for the current gallery action to finish.";
    if (error.code === "gallery_link_required") return "The manual gallery needs to be linked before its photographs can be loaded.";
  }
  return recoveryMessage(error);
}

type Failure = { message: string; requestId?: string };

function failure(error: unknown): Failure {
  return { message: errorMessage(error), ...(error instanceof JournalRequestError && { requestId: error.requestId }) };
}

function UploadDialog({ gallery, onClose, onUpload, capacity }: {
  gallery: AttractionPhotos; onClose: () => void; onUpload: (file: File) => Promise<void>; capacity: boolean;
}) {
  const [selected, setSelected] = useState<{ file: File; url: string } | null>(null);
  const [problem, setProblem] = useState<Failure | null>(null);
  const [busy, setBusy] = useState(false);
  const lock = useRef(false);
  useEffect(() => () => { if (selected) URL.revokeObjectURL(selected.url); }, [selected]);

  function choose(files: FileList | null) {
    if (!files?.length) return;
    const file = files[0]!;
    const message = files.length > 1 ? "Choose one photograph at a time." : validateUpload(file);
    setProblem(message ? { message } : null);
    setSelected(message ? null : { file, url: URL.createObjectURL(file) });
  }

  async function submit() {
    if (!selected || lock.current || capacity) return;
    lock.current = true;
    setBusy(true);
    setProblem(null);
    try { await onUpload(selected.file); onClose(); }
    catch (error) { setProblem(failure(error)); }
    finally { lock.current = false; setBusy(false); }
  }

  return <Dialog.Root open onOpenChange={(open) => { if (!open && !lock.current) onClose(); }}>
    <Dialog.Portal>
      <Dialog.Backdrop className="f19-dialog-backdrop" />
      <Dialog.Popup className="f19-dialog">
        <Dialog.Title className="type-headline-sm">Add your own photo</Dialog.Title>
        <Dialog.Description className="type-body-md text-on-surface-variant mt-2">
          {destinationName(gallery.place)} · JPEG, PNG or WebP up to 5 MiB.
        </Dialog.Description>
        <div className="f19-drop" onDragOver={(event) => event.preventDefault()} onDrop={(event) => {
          event.preventDefault();
          if (!busy && !capacity) choose(event.dataTransfer.files);
        }}>
          <MaterialIcon name="cloud_upload" className="text-headline-sm text-primary" />
          <p>Drop a photograph here or choose a file.</p>
          <input type="file" aria-label="Choose photograph" accept="image/jpeg,image/png,image/webp" disabled={busy || capacity}
            onChange={(event) => { choose(event.target.files); event.target.value = ""; }} />
        </div>
        {selected && <figure className="mt-3 flex items-center gap-3 rounded-md border border-outline-variant p-3">
          {/* eslint-disable-next-line @next/next/no-img-element -- object URL local preview */}
          <img src={selected.url} alt="Selected photograph preview" className="h-16 w-20 shrink-0 rounded object-cover" />
          <figcaption className="min-w-0 wrap-anywhere">
            <p>{selected.file.name}</p><p className="type-body-sm text-on-surface-variant">{Math.ceil(selected.file.size / 1024)} KiB</p>
          </figcaption>
        </figure>}
        {capacity && <p role="alert" className="mt-3 text-error">This gallery already has eight traveller photographs.</p>}
        {problem && <div className="mt-3"><InlineAlert tone="error" title="Could not add the photograph" message={problem.message} />
          <RequestReference requestId={problem.requestId} /></div>}
        <div className="mt-5 flex flex-wrap justify-end gap-2">
          <Dialog.Close render={<SecondaryButton disabled={busy} />}>Cancel</Dialog.Close>
          <PrimaryButton onClick={() => void submit()} disabled={!selected || capacity} loading={busy} loadingLabel="Uploading photograph…">Upload photograph</PrimaryButton>
        </div>
      </Dialog.Popup>
    </Dialog.Portal>
  </Dialog.Root>;
}

export function GalleryManager({ workspace, openPhotos }: { workspace: GalleryWorkspace; openPhotos: OpenPhotos }) {
  const { journal, links, busy, editable } = workspace;
  const reduced = useReducedMotion();
  const [upload, setUpload] = useState<string | null>(null);
  const [deletion, setDeletion] = useState<{ destination: string; photo: PhotoRecord; number: number } | null>(null);
  const [message, setMessage] = useState<{ title: string; body: string; problem?: Failure } | null>(null);
  const focus = useRef<HTMLElement | null>(null);
  const removeFocus = useRef<HTMLElement | null>(null);
  const selected = journal.attractions.find(({ place }) => place.destination_id === upload);

  function retry(destination?: string) {
    setMessage(null);
    void workspace.retry(destination).then(({ attractions, count }) => {
      setMessage({ title: "Photo search finished",
        body: `${formatPhotoCountLabel(count)} returned across ${attractions} ${attractions === 1 ? "attraction" : "attractions"}. Previously available photographs are retained when the search returns none.` });
    }).catch((error: unknown) => setMessage({ title: "Photo search could not finish", body: errorMessage(error), problem: failure(error) }));
  }

  function galleryCard(gallery: AttractionPhotos, index: number) {
    const { place, photos, status, partial } = gallery;
    const id = place.destination_id;
    const linked = links[id];
    const automatic = photos.filter((photo) => photo.source === "automatic");
    const manual = photos.filter((photo) => photo.source === "manual");
    const cover = photos[0];
    const unavailable = status === "unavailable" ? "Photo lookup unavailable" : "No photographs available";
    return <motion.article key={id} data-attraction-id={id} initial={reduced ? false : { y: 5 }}
      animate={{ y: 0 }} transition={{ duration: .24, delay: reduced ? 0 : Math.min(index, 2) * .035 }} className="f19-gallery-card">
      <div className="f19-gallery-cover">
        {cover ? <AttractionThumbnail key={cover.src} photo={cover} onClick={() => openPhotos(gallery, 0)} className="!rounded-none !border-0" /> :
          <MissingPhotoPlaceholder label={unavailable} aspectClass="aspect-[4/3]" className="!rounded-none !border-0" />}
      </div>
      <div className="f19-gallery-body">
        <header className="space-y-2">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <ProvenanceBadge kind={place.source === "requested" ? "user-provided" : "optional-discovery"}
              labelOverride={place.source === "requested" ? "Requested" : journal.kind === "sample" ? "Optional discovery" : "AI discovered"} />
            <p className="type-label-md tabular-nums">{formatPhotoCountLabel(photos.length)}</p>
          </div>
          <h4 id={`attraction-heading-${id}`} tabIndex={-1} className="type-headline-sm wrap-anywhere">{destinationName(place)}</h4>
          {geography(place) && <p className="type-body-sm text-on-surface-variant wrap-anywhere">{geography(place)}</p>}
          {photos.length > 0 && <p className="type-body-sm text-on-surface-variant">{automatic.length} automatic · {manual.length} traveller-uploaded{partial ? " · Partial availability" : ""}</p>}
        </header>
        {cover && <PhotoAttribution photo={cover} />}
        {photos.length > 1 && <div className="f19-contact-sheet">
          <ResponsiveThumbnailGrid compact photos={photos.slice(1)} onSelectPhoto={(i) => openPhotos(gallery, i + 1)} />
        </div>}
        {editable && linked?.id && !linked.complete &&
          <p className="type-body-sm text-on-surface-variant">This trip has a linked gallery. Uploads known to this tab are shown here. A combined search can load its other photographs when authorized.</p>}
        {editable && linked?.id && !linked.linked && journal.savedId &&
          <p className="type-body-sm text-on-surface-variant">Gallery created. Adding a photo will retry linking it to this trip.</p>}
        {editable && linked?.uncertain &&
          <p className="type-body-sm text-error">Gallery creation was unconfirmed. Check the original session and local gallery storage before attempting recovery.</p>}
        {editable && manual.length > 0 && <ul className="mt-2 divide-y divide-outline-variant">
          <AnimatePresence initial={false}>
            {manual.map((photo, index) => {
              const ids = protectedPhotoIds(photo);
              if (!ids || ids.gallery !== linked?.id) return null;
              return <motion.li key={photo.src} exit={reduced ? undefined : { opacity: 0, y: -3 }} className="flex flex-wrap items-center justify-between gap-1">
                <button type="button" className="journal-underlined text-body-sm" onClick={() => openPhotos(gallery, photos.indexOf(photo))}>Traveller photo {index + 1}</button>
                <button type="button" disabled={Boolean(busy)} className="min-h-11 text-body-sm text-error underline underline-offset-4"
                  onClick={(event) => {
                    removeFocus.current = event.currentTarget;
                    setDeletion({ destination: id, photo, number: index + 1 });
                  }}>Delete traveller photo {index + 1}</button>
              </motion.li>;
            })}
          </AnimatePresence>
        </ul>}
        <div className="f19-actions">
          {cover && <PrimaryButton onClick={() => openPhotos(gallery, 0)}>View Gallery</PrimaryButton>}
          {editable && <SecondaryButton disabled={Boolean(busy) || Boolean(linked?.uncertain || linked?.uploadUncertain) || manual.length >= MAX_MANUAL_GALLERY_IMAGES}
            onClick={(event) => { focus.current = event.currentTarget; setUpload(id); }}>Add Your Own Photo</SecondaryButton>}
          {editable && linked?.id && (!linked.complete || linked.uploadUncertain) && (!journal.savedId || linked.linked) &&
            <button type="button" className="journal-underlined type-body-sm" disabled={Boolean(busy)} onClick={() => retry(id)}>Load gallery &amp; search photos</button>}
        </div>
        {editable && manual.length >= MAX_MANUAL_GALLERY_IMAGES && <p className="type-body-sm text-on-surface-variant">Gallery limit reached.</p>}
      </div>
    </motion.article>;
  }

  return <section className="f19-gallery space-y-6">
    <header className="f19-gallery-intro">
      <div className="space-y-2">
        <p className="journal-kicker">Wikimedia Commons{editable ? " & personal uploads" : ""}</p>
        <h2 className="type-headline-md">Attractions &amp; Photo Galleries</h2>
        <p className="type-body-md text-on-surface-variant">{editable ?
          "Explore the photographs found for your journey, or add your own." : "Browse the photographs supplied with this itinerary."}</p>
      </div>
      {editable && journal.attractions.length > 0 && <div className="space-y-2">
        <SecondaryButton disabled={Boolean(busy && busy !== "search")} loading={busy === "search"} loadingLabel="Searching itinerary photographs…"
          onClick={() => retry()}>Retry Photo Search</SecondaryButton>
        <p className="type-body-sm text-on-surface-variant max-w-xs">Searches all attractions in this itinerary.{journal.kind === "current" ? " Updates apply to this tab." : ""}</p>
      </div>}
    </header>
    {message && <div role="status">
      <InlineAlert tone={message.problem ? "error" : "success"} title={message.title} message={message.body} />
      <RequestReference requestId={message.problem?.requestId} />
    </div>}
    {!journal.attractions.length && <p>No attractions were identified in this itinerary.</p>}
    {(["requested", "discovered"] as const).map((kind) => {
      const galleries = journal.attractions.filter(({ place }) => place.source === kind);
      return galleries.length ? <section key={kind} className="space-y-4">
        <h3 className="type-headline-sm">{kind === "requested" ? "Requested Attractions" : journal.kind === "sample" ? "Optional Discoveries" : "AI-Discovered Attractions"}</h3>
        <div className={kind === "requested" ? "f19-requested" : "f19-discovered"}>{galleries.map(galleryCard)}</div>
      </section> : null;
    })}
    {selected && <UploadDialog key={selected.place.destination_id} gallery={selected}
      capacity={selected.photos.filter((photo) => photo.source === "manual").length >= MAX_MANUAL_GALLERY_IMAGES}
      onClose={() => { setUpload(null); requestAnimationFrame(() => focus.current?.focus()); }}
      onUpload={async (file) => {
        await workspace.upload(selected.place.destination_id, file);
        editorialToast.success("Photograph added");
      }} />}
    <ConfirmationDialog open={Boolean(deletion)} onOpenChange={(open) => { if (!open) setDeletion(null); }}
      title="Delete traveller photograph?"
      description={deletion ? `Traveller photograph ${deletion.number} will be removed from its gallery. Automatic photographs are kept.` : ""}
      confirmLabel="Delete photograph" onConfirm={() => {
        if (!deletion) return;
        void workspace.remove(deletion.destination, deletion.photo).then(() => {
          editorialToast.success("Photograph deleted");
          requestAnimationFrame(() => document.getElementById(`attraction-heading-${deletion.destination}`)?.focus({ preventScroll: true }));
        }).catch((error: unknown) => {
          setMessage({ title: "Could not delete the photograph", body: errorMessage(error), problem: failure(error) });
          removeFocus.current?.focus();
        });
      }} />
  </section>;
}
