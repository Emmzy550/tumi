import { Compass } from "lucide-react";
import { Link } from "react-router-dom";
import { EmptyState } from "../components/ui";
import { useDocumentTitle } from "../hooks";

export default function NotFound() {
  useDocumentTitle("Not found");
  return (
    <EmptyState icon={Compass} title="This page doesn't exist"
      body="The link may be old, or the record may belong to another company."
      action={<Link className="t-btn t-btn--secondary t-btn--sm" to="/">Go to Today</Link>} />
  );
}
