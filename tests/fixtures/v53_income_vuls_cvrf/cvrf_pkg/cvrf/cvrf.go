// Package cvrf parses Cisco/CIAC CVRF 1.1/1.2 XML documents into a
// normalized vulnerability model. It exists to give vuls a "CVRF
// repository" source: vendor XML feeds (e.g. tools.cisco.com
// contentxml/.../cvrf/*.xml) become machine-readable vuln records.
//
// Namespace handling: CVRF documents mix prefixed (cvrf:) and
// default-namespace (prod/vuln) elements. encoding/xml matches tags on
// local name only, so plain local-name tags cover both styles.
package cvrf

import (
	"encoding/xml"
	"fmt"
	"io"
	"os"
	"strconv"
	"strings"
)

// Score is one CVSS score set (v2, v3 or v4).
type Score struct {
	Version  string  `json:"version"`
	Base     float64 `json:"base"`
	Vector   string  `json:"vector,omitempty"`
	Severity string  `json:"severity,omitempty"`
}

// ProductStatus links a ProductID to an impact status.
type ProductStatus struct {
	Type      string `json:"type"` // Known Affected | Known Not Affected | First Fixed
	ProductID string `json:"product_id"`
	Product   string `json:"product,omitempty"`
}

// Vulnerability is one normalized CVRF vulnerability record.
type Vulnerability struct {
	Title        string          `json:"title"`
	ID           string          `json:"id"`          // vendor/system ID when no CVE
	SystemName   string          `json:"system_name"` // e.g. "Cisco Bug ID"
	CVEs         []string        `json:"cves"`
	Scores       []Score         `json:"scores"`
	Statuses     []ProductStatus `json:"statuses"`
	URLs         []string        `json:"urls"`
	Remediations []string        `json:"remediations,omitempty"`
}

// Document is a parsed CVRF document.
type Document struct {
	Title           string            `json:"title"`
	Type            string            `json:"type"`
	Publisher       string            `json:"publisher"`
	Products        map[string]string `json:"products"` // ProductID -> FullProductName
	Vulnerabilities []Vulnerability   `json:"vulnerabilities"`
}

// ---- raw XML shapes (local-name tags; namespaces intentionally ignored) ----

type xmlDoc struct {
	XMLName         xml.Name       `xml:"cvrfdoc"`
	Title           string         `xml:"DocumentTitle"`
	Type            string         `xml:"DocumentType"`
	Publisher       xmlPublisher   `xml:"DocumentPublisher"`
	ProductTree     xmlProductTree `xml:"ProductTree"`
	Vulnerabilities []xmlVuln      `xml:"Vulnerability"`
}

type xmlPublisher struct {
	Name string `xml:",chardata"` // Type attr carries vendor/org label
	Type string `xml:"Type,attr"`
}

type xmlProductTree struct {
	Branches []xmlBranch `xml:"Branch"`
}

type xmlBranch struct {
	Type string        `xml:"Type,attr"`
	Name string        `xml:"Name,attr"`
	Full []xmlFullName `xml:"FullProductName"`
	Sub  []xmlBranch   `xml:"Branch"`
}

type xmlFullName struct {
	ProductID string `xml:"ProductID,attr"`
	Name      string `xml:",chardata"`
}

type xmlVuln struct {
	Title           string           `xml:"Title"`
	ID              xmlID            `xml:"ID"`
	CVE             string           `xml:"CVE"`
	Notes           []xmlNote        `xml:"Notes>Note"`
	ProductStatuses []xmlStatus      `xml:"ProductStatuses>Status"`
	ScoreSets       xmlScoreSets     `xml:"CVSSScoreSets"`
	Remediations    []xmlRemediation `xml:"Remediations>Remediation"`
	References      []xmlReference   `xml:"References>Reference"`
}

type xmlID struct {
	SystemName string `xml:"SystemName,attr"`
	Value      string `xml:",chardata"`
}

type xmlNote struct {
	Title string `xml:"Title,attr"`
	Body  string `xml:",chardata"`
}

type xmlStatus struct {
	Type      string `xml:"Type,attr"`
	ProductID string `xml:"ProductID"`
}

type xmlScoreSets struct {
	V2 *xmlScoreSet `xml:"ScoreSetV2"`
	V3 *xmlScoreSet `xml:"ScoreSetV3"`
	V4 *xmlScoreSet `xml:"ScoreSetV4"`
}

type xmlScoreSet struct {
	BaseV2   string `xml:"BaseScoreV2"`
	VectorV2 string `xml:"VectorV2"`
	BaseV3   string `xml:"BaseScoreV3"`
	VectorV3 string `xml:"VectorV3"`
	BaseV4   string `xml:"BaseScoreV4"`
	VectorV4 string `xml:"VectorV4"`
	Severity string `xml:"Severity"`
}

type xmlRemediation struct {
	Type        string `xml:"Type,attr"`
	Description string `xml:"Description"`
}

type xmlReference struct {
	URL  string `xml:"URL"`
	Desc string `xml:"Description"`
}

func parseScore(version, baseStr, vector string) (Score, error) {
	base, err := strconv.ParseFloat(strings.TrimSpace(baseStr), 64)
	if err != nil {
		return Score{}, fmt.Errorf("cvrf: bad %s base score %q: %w", version, baseStr, err)
	}
	return Score{Version: version, Base: base, Vector: strings.TrimSpace(vector)}, nil
}

func collectProducts(branches []xmlBranch, out map[string]string) {
	for _, b := range branches {
		for _, fp := range b.Full {
			out[fp.ProductID] = strings.TrimSpace(fp.Name)
		}
		collectProducts(b.Sub, out)
	}
}

func (s xmlScoreSets) scores() ([]Score, error) {
	var out []Score
	add := func(version string, set *xmlScoreSet) error {
		if set == nil {
			return nil
		}
		var base, vec string
		switch version {
		case "v2":
			base, vec = set.BaseV2, set.VectorV2
		case "v3":
			base, vec = set.BaseV3, set.VectorV3
		case "v4":
			base, vec = set.BaseV4, set.VectorV4
		}
		if strings.TrimSpace(base) == "" {
			return nil
		}
		sc, err := parseScore(version, base, vec)
		if err != nil {
			return err
		}
		sc.Severity = strings.TrimSpace(set.Severity)
		out = append(out, sc)
		return nil
	}
	if err := add("v2", s.V2); err != nil {
		return nil, err
	}
	if err := add("v3", s.V3); err != nil {
		return nil, err
	}
	if err := add("v4", s.V4); err != nil {
		return nil, err
	}
	return out, nil
}

// Parse reads a CVRF document and returns the normalized model.
func Parse(r io.Reader) (*Document, error) {
	var raw xmlDoc
	dec := xml.NewDecoder(r)
	if err := dec.Decode(&raw); err != nil {
		return nil, fmt.Errorf("cvrf: decode: %w", err)
	}

	doc := &Document{
		Title:     strings.TrimSpace(raw.Title),
		Type:      strings.TrimSpace(raw.Type),
		Publisher: strings.TrimSpace(raw.Publisher.Type),
		Products:  map[string]string{},
	}
	collectProducts(raw.ProductTree.Branches, doc.Products)

	for _, v := range raw.Vulnerabilities {
		rec := Vulnerability{
			Title:      strings.TrimSpace(v.Title),
			ID:         strings.TrimSpace(v.ID.Value),
			SystemName: strings.TrimSpace(v.ID.SystemName),
		}
		if rec.ID != "" && strings.HasPrefix(strings.ToUpper(rec.ID), "CVE-") {
			rec.CVEs = append(rec.CVEs, rec.ID)
		}
		// Some docs carry the CVE only in a dedicated <CVE> element.
		if cve := strings.TrimSpace(v.CVE); cve != "" && !contains(rec.CVEs, cve) {
			rec.CVEs = append(rec.CVEs, cve)
		}
		scores, err := v.ScoreSets.scores()
		if err != nil {
			return nil, err
		}
		rec.Scores = scores
		for _, st := range v.ProductStatuses {
			rec.Statuses = append(rec.Statuses, ProductStatus{
				Type:      strings.TrimSpace(st.Type),
				ProductID: strings.TrimSpace(st.ProductID),
				Product:   doc.Products[strings.TrimSpace(st.ProductID)],
			})
		}
		for _, rem := range v.Remediations {
			if d := strings.TrimSpace(rem.Description); d != "" {
				rec.Remediations = append(rec.Remediations, d)
			}
		}
		for _, ref := range v.References {
			if u := strings.TrimSpace(ref.URL); u != "" {
				rec.URLs = append(rec.URLs, u)
			}
		}
		doc.Vulnerabilities = append(doc.Vulnerabilities, rec)
	}
	return doc, nil
}

// ParseFile is a convenience wrapper around Parse.
func ParseFile(path string) (*Document, error) {
	f, err := os.Open(path)
	if err != nil {
		return nil, err
	}
	defer f.Close()
	return Parse(f)
}

func contains(xs []string, s string) bool {
	for _, x := range xs {
		if x == s {
			return true
		}
	}
	return false
}
