# Sealwax RPMs

Unofficial [Sealwax](https://github.com/PixDevsApps/sealwax) packages for Fedora 44, Fedora 45 and Rawhide on x86_64.

```sh
sudo dnf copr enable grantson/sealwax
sudo dnf install sealwax
```

Updates arrive through DNF. The RPM includes the upstream desktop launcher, D-Bus activation, icons, AppStream metadata and user guide. It omits the Arch Linux update helper and its polkit policy.

## What the RPM contains

COPR packages the **unmodified upstream x86_64 executable** from the signed release. This preserves the Microsoft OAuth registration supplied by the publisher for IMAP and SMTP. The RPM build does not recompile Rust. The matching Git source archive is included in the source RPM.

The build checks the release digest and signature against the public key from [upstream](https://github.com/PixDevsApps/sealwax/blob/v1.9.4/packaging/release-key.asc), fingerprint `F4B547DC29F4B463333B0778C3A84406A8A78141`. It checks the version, architecture and crate licenses, loads the executable against the Fedora libraries and validates the desktop metadata. Changes to the release key or unrecognized dependency licenses require review.

## Updates

[GitHub Actions](https://github.com/sos-michael/sealwax-copr/actions/workflows/releases.yml) checks the latest stable release every Monday at 14:43 UTC and on packaging changes. It submits a pinned source recipe to [COPR](https://copr.fedorainfracloud.org/coprs/grantson/sealwax/) and waits for the builds. A successful build covering the same inputs and targets is reused. A retry, a changed recipe or a forced rebuild increments the RPM release for the same upstream version.

To check manually, use **Run workflow**. The optional force setting requests a rebuild. The workflow uses the repository secret `COPR_CONFIG`. Never commit COPR credentials.

For local checks, install the packages in `requirements.txt` in a virtual environment with Python 3.11 or newer. Run `python -m unittest -v` and `python weekly.py --dry-run`.
