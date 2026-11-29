import { apiDownload, notFoundResponse } from "@/lib/api";
import { isInvoiceId } from "@/lib/invoices";

/** Streams the invoice's archive record (ADR-032) from the API as a ZIP download. */
export async function GET(
  _request: Request,
  { params }: RouteContext<"/invoices/[id]/archive">,
) {
  const { id } = await params;
  if (!isInvoiceId(id)) {
    return notFoundResponse();
  }
  return apiDownload(`/invoices/${id}/archive`);
}
