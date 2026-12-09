# Synthetic guest apps and registry values. The provisioner test serves the
# URLs on localhost and sets NACRE_PROVISION_TEST_ROOT to its temporary root.
{
  programs.winboat.enable = true;
  programs.winboat.guest = {
    apps = {
      nacre-fixture-signed = {
        url = "https://localhost:47613/nacre-fixture-signed.exe";
        verify.signer = "Nacre Fixture Publisher";
        arguments = [
          "--marker=%NACRE_PROVISION_TEST_ROOT%\\markers"
          "--create=%NACRE_PROVISION_TEST_ROOT%\\apps\\signed\\app.exe"
          "--label=a \"quoted\" value"
        ];
        installed = "%NACRE_PROVISION_TEST_ROOT%\\apps\\signed\\app.exe";
      };
      # The served file differs from this fixed hash, so verification fails.
      nacre-fixture-hashed = {
        url = "https://localhost:47613/nacre-fixture-hashed.exe";
        verify.sha256 = "0000000000000000000000000000000000000000000000000000000000000000";
        arguments = [
          "--marker=%NACRE_PROVISION_TEST_ROOT%\\markers"
          "--create=%NACRE_PROVISION_TEST_ROOT%\\apps\\hashed\\app.exe"
        ];
        installed = "%NACRE_PROVISION_TEST_ROOT%\\apps\\hashed\\app.exe";
      };
    };
    registry = {
      "HKCU\\Software\\NacreFixture\\Provision" = {
        "" = {
          type = "string";
          value = "fixture default";
        };
        Text = {
          type = "string";
          value = "Grüße 東京";
        };
        Expand = {
          type = "expandString";
          value = "%SystemRoot%\\NacreFixture";
        };
        Lines = {
          type = "multiString";
          value = [
            "first line"
            "second line"
          ];
        };
        DwordZero = {
          type = "dword";
          value = 0;
        };
        DwordSignedMax = {
          type = "dword";
          value = 2147483647;
        };
        DwordHighBit = {
          type = "dword";
          value = 2147483648;
        };
        DwordMax = {
          type = "dword";
          value = 4294967295;
        };
        QwordMax = {
          type = "qword";
          value = 9223372036854775807;
        };
      };
    };
  };
}
