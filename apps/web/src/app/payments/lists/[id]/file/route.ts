import { apiDownload, notFoundResponse } from "@/lib/api";
import { isInvoiceId } from "@/lib/invoices";

/** Streams a payment list from the API with the user's session, as a download. */
export async function GET(
  _request: Request,
  { params }: RouteContext<"/payments/lists/[id]/file">,
) {
  const { id } = await params;
  // List IDs are UUIDs, like invoice IDs.
  if (!isInvoiceId(id)) {
    return notFoundResponse();
  }
  return apiDownload(`/payments/lists/${id}/file`);
}
