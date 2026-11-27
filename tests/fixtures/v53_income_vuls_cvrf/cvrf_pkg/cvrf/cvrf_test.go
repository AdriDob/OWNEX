package cvrf

import (
	"os"
	"strings"
	"testing"
)

// Real Cisco advisory CVRF captured from
// https://tools.cisco.com/security/center/contentxml/CiscoSecurityAdvisory/cisco-sa-20190212-nae-dos/cvrf/cisco-sa-20190212-nae-dos_cvrf.xml
func TestParseRealCiscoCVRF(t *testing.T) {
	f, err := os.Open("testdata/cisco-sa-20190212-nae-dos_cvrf.xml")
	if err != nil {
		t.Fatal(err)
	}
	defer f.Close()

	doc, err := Parse(f)
	if err != nil {
		t.Fatalf("parse: %v", err)
	}
	if doc.Title == "" {
		t.Fatal("empty document title")
	}
	if len(doc.Vulnerabilities) != 1 {
		t.Fatalf("want 1 vulnerability, got %d", len(doc.Vulnerabilities))
	}
	v := doc.Vulnerabilities[0]
	if len(v.CVEs) != 1 || v.CVEs[0] != "CVE-2019-1688" {
		t.Fatalf("unexpected CVEs: %v", v.CVEs)
	}
	if v.ID != "CSCvo18229" || v.SystemName != "Cisco Bug ID" {
		t.Fatalf("unexpected vendor id: %q (%q)", v.ID, v.SystemName)
	}
	var v3 *Score
	for i := range v.Scores {
		if v.Scores[i].Version == "v3" {
			v3 = &v.Scores[i]
		}
	}
	if v3 == nil || v3.Base != 7.7 {
		t.Fatalf("want CVSSv3 base 7.7, got %+v", v.Scores)
	}
	if v3.Vector == "" {
		t.Fatal("missing CVSSv3 vector")
	}
	if len(v.Statuses) != 1 || v.Statuses[0].Type != "Known Affected" {
		t.Fatalf("unexpected statuses: %+v", v.Statuses)
	}
	if v.Statuses[0].Product != "Cisco Network Assurance Engine" {
		t.Fatalf("product name not resolved: %q", v.Statuses[0].Product)
	}
	if len(v.URLs) == 0 {
		t.Fatal("no reference URLs")
	}
}

func TestParseRejectsGarbage(t *testing.T) {
	if _, err := Parse(strings.NewReader("not xml at all")); err == nil {
		t.Fatal("expected decode error")
	}
}

func TestParseEmptyDocument(t *testing.T) {
	doc, err := Parse(strings.NewReader(`<cvrfdoc xmlns:cvrf="http://docs.oasis-open.org/csaf/ns/csaf-cvrf/v1.2/cvrf"/>`))
	if err != nil {
		t.Fatalf("parse: %v", err)
	}
	if len(doc.Vulnerabilities) != 0 {
		t.Fatalf("unexpected vulns: %+v", doc.Vulnerabilities)
	}
}
