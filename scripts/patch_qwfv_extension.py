import argparse
import shutil
import subprocess
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_EXTENSION_DIR = (
    PROJECT_ROOT / "extensions" / "qwfv-integration-chrome-extension-1.0.0"
)
BUNDLE_NAME = "content.bundle.js"
MARKER = "aerosus.de/onestepcheckout"
ANCHOR = "case 0:if(t=window.location.href,new URLSearchParams({url:t}),console.log(t),"

QWFV_SITE_CONFIGS = (
    'if(t.indexOf("aerosus.de/onestepcheckout")>=0)return e.abrupt("return",[{'
    'button:".btn-place-order",addresses:[{street:"#shipping-street",'
    'city:"#shipping-city",postalcode:"#shipping-postcode",'
    'country:"#shipping-country_id"}],countryFormat:"iso2",'
    'countryUseSelectValue:!0,minChars:3,thirdPartyService:!0,'
    'continueAfterFirstError:!1,showConfirmationDialog:0,'
    'checkAddressIfFocusLost:!1,onError:function(e){console.log(e)}}]);'
    'if(t.indexOf("abakusmusik.de/checkout/onepage/")>=0)return e.abrupt("return",[{'
    'button:"#billing-buttons-container button",addresses:[{'
    'street:"input[id=\'billing:street1\']",city:"input[id=\'billing:city\']",'
    'postalcode:"input[id=\'billing:postcode\']",'
    'country:"select[id=\'billing:country_id\']"}],countryFormat:"iso2",'
    'countryUseSelectValue:!0,minChars:3,thirdPartyService:!0,'
    'continueAfterFirstError:!1,showConfirmationDialog:0,'
    'checkAddressIfFocusLost:!1,onError:function(e){console.log(e)}}]);'
    'if(t.indexOf("abo.nz.de/checkout/index/onestepcheckout/")>=0)return e.abrupt("return",[{'
    'button:"button.action.primary.checkout",addresses:[{'
    'street:"input[name=\'billingAddress.street\']",'
    'houseNo:"input[name=\'billingAddress.hausnummer\']",'
    'postalcode:"input[name=\'billingAddress.plz\']",'
    'city:"input[name=\'billingAddress.ort\']",'
    'country:"select[name=\'billingAddress.country\']"}],countryFormat:"G_NAME",'
    'countryUseSelectValue:!0,minChars:3,thirdPartyService:!0,'
    'continueAfterFirstError:!1,showConfirmationDialog:0,'
    'checkAddressIfFocusLost:!1,onError:function(e){console.log(e)}}]);'
    'if(t.indexOf("4boarder.de/onestepcheckout/")>=0)return e.abrupt("return",[{'
    'button:"#onestepcheckout-place-order",addresses:[{'
    'street:"input[id=\'billing:street1\']",city:"input[id=\'billing:city\']",'
    'postalcode:"input[id=\'billing:postcode\']",'
    'country:"select[id=\'billing:country_id\']"}],countryFormat:"iso2",'
    'countryUseSelectValue:!0,minChars:3,thirdPartyService:!0,'
    'continueAfterFirstError:!1,showConfirmationDialog:0,'
    'checkAddressIfFocusLost:!1,onError:function(e){console.log(e)}}]);'
    'if(t.indexOf("50-ml.de/checkout")>=0)return e.abrupt("return",[{'
    'button:".checkout-nav-main button.btn-primary",addresses:[{'
    'street:"#shipping #shipping-street-0:not(#checkout-shipping-address-dialog #shipping-street-0)",'
    'city:"#shipping #shipping-city:not(#checkout-shipping-address-dialog #shipping-city)",'
    'postalcode:"#shipping #shipping-postcode:not(#checkout-shipping-address-dialog #shipping-postcode)",'
    'region:"#shipping #shipping-region:not(#checkout-shipping-address-dialog #shipping-region)",'
    'country:"#shipping #shipping-country_id:not(#checkout-shipping-address-dialog #shipping-country_id)"}],'
    'triggerElement:"#billing-as-shipping",countryFormat:"iso2",'
    'countryUseSelectValue:!0,minChars:3,thirdPartyService:!0,'
    'continueAfterFirstError:!1,showConfirmationDialog:0,'
    'checkAddressIfFocusLost:!1,onError:function(e){console.log(e)}}]);'
)

REPLACEMENT = (
    "case 0:t=window.location.href;new URLSearchParams({url:t}),console.log(t);"
    + QWFV_SITE_CONFIGS
    + "if("
)


def apply_patch(extension_dir: Path) -> Path:
    bundle = extension_dir / BUNDLE_NAME
    if not bundle.exists():
        raise SystemExit(f"extension bundle not found: {bundle}")

    backup = Path(str(bundle) + ".orig")
    if backup.exists():
        source = backup.read_text(encoding="utf-8")
        if MARKER in source:
            raise SystemExit(f"backup already contains the patch: {backup}")
    else:
        source = bundle.read_text(encoding="utf-8")
        if MARKER in source:
            raise SystemExit(
                "bundle is already patched but the original backup is missing; "
                f"restore the original bundle first: {bundle}"
            )
        shutil.copy2(bundle, backup)

    if source.count(ANCHOR) != 1:
        raise SystemExit(
            f"unexpected bundle layout; expected one patch anchor in {bundle}"
        )

    patched = source.replace(ANCHOR, REPLACEMENT, 1)
    if MARKER not in patched:
        raise SystemExit("patch was not applied")

    bundle.write_text(patched, encoding="utf-8")
    return bundle


def check_syntax(bundle: Path) -> None:
    node = shutil.which("node")
    if not node:
        print("node not found; skipped JavaScript syntax check")
        return
    result = subprocess.run(
        [node, "--check", str(bundle)],
        capture_output=True,
        text=True,
    )
    if result.returncode != 0:
        raise SystemExit(result.stderr.strip() or "node --check failed")
    print("JavaScript syntax check passed")


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Apply the QWFV site-config patch to the unpacked extension."
    )
    parser.add_argument(
        "--extension-dir",
        type=Path,
        default=DEFAULT_EXTENSION_DIR,
        help=f"unpacked QWFV extension directory (default: {DEFAULT_EXTENSION_DIR})",
    )
    args = parser.parse_args()

    extension_dir = args.extension_dir.resolve()
    bundle = apply_patch(extension_dir)
    check_syntax(bundle)
    print(f"patched: {bundle}")
    print(f"backup: {Path(str(bundle) + '.orig')}")


if __name__ == "__main__":
    sys.exit(main())
