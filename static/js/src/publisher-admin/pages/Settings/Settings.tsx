import { useAtomValue } from "jotai";
import { Row, Col } from "@canonical/react-components";
import ListingGuidance from "./ListingGuidance";

import { packageDataState } from "../../state/atoms";
import { capitalize } from "../../utils";

import type { Package } from "../../types";

function Settings() {
  const packageData = useAtomValue<Package | undefined>(packageDataState);
  const status = packageData ? capitalize(packageData.status) : "";
  const listingStatus = packageData?.unlisted ? "Unlisted" : "Listed";
  const statusLabel = packageData ? `${status} (${listingStatus})` : "";

  return (
    <section className="p-strip u-no-padding--top">
      <Row>
        <Col size={2}>
          <p>Status:</p>
        </Col>
        <Col size={8}>
          <p>{statusLabel}</p>
        </Col>
      </Row>
      {packageData?.unlisted && <ListingGuidance />}
    </section>
  );
}

export default Settings;
