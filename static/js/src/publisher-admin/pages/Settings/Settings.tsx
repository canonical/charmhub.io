import { useAtomValue } from "jotai";
import { Row, Col, Tooltip, Icon } from "@canonical/react-components";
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
          <p>
            {statusLabel}{" "}
            <Tooltip
              autoAdjust
              message="Listed charms appear in Charmhub search results. Unlisted charms can still be deployed by anyone who knows their name."
            >
              <button
                type="button"
                className="p-button--base has-icon is-dense u-no-margin--bottom"
              >
                <Icon name="information">About listing status</Icon>
              </button>
            </Tooltip>
          </p>
        </Col>
      </Row>
      {packageData?.unlisted && <ListingGuidance />}
    </section>
  );
}

export default Settings;
