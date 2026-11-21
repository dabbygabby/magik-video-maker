const MAX_SIDE = 2600; // px; a phone screenshot is about 1179x2556 and the close-ups need that detail; only larger images shrink

/** The screenshot as a JPEG data URL, its longest side at most MAX_SIDE px. */
export const readDataUrl = async (file: File): Promise<string> => {
  const bitmap = await createImageBitmap(file);
  const k = Math.min(1, MAX_SIDE / Math.max(bitmap.width, bitmap.height));
  const canvas = document.createElement("canvas");
  canvas.width = Math.round(bitmap.width * k);
  canvas.height = Math.round(bitmap.height * k);
  canvas.getContext("2d")!.drawImage(bitmap, 0, 0, canvas.width, canvas.height);
  bitmap.close();
  return canvas.toDataURL("image/jpeg", 0.9);
};

/** The base64 part of a data URL. */
export const dataUrlBase64 = (dataUrl: string): string => dataUrl.replace(/^data:[^,]*,/, "");
