import { useAtomValue } from "jotai";
import { Row, Col, Tooltip } from "@canonical/react-components";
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
      {packageData?.unlisted && <ListingGuidance />}
      <Row>
        <Col size={2}>
          <p>Status:</p>
        </Col>
        <Col size={8}>
          <p>
            {statusLabel}{" "}
            <Tooltip
              autoAdjust
              message="Listed charms appear in Charmhub Search results. Unlisted charms can still be deployed by anyone who know their name, provided there is an active release."
            >
              <button
                type="button"
                className="p-button--base has-icon is-dense u-no-margin--bottom"
              >
                <i className="p-icon--information">About Listing Status</i>
              </button>
            </Tooltip>
          </p>
        </Col>
      </Row>
    </section>
  );
}

export default Settings;
