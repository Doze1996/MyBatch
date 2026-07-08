import fs from "node:fs/promises";
import { SpreadsheetFile, Workbook } from "@oai/artifact-tool";

const outputDir = "templates";
await fs.mkdir(outputDir, { recursive: true });

const workbook = Workbook.create();
const metadata = workbook.worksheets.add("job_metadata");
const seq = workbook.worksheets.add("job_seq");

metadata.showGridLines = false;
seq.showGridLines = false;

metadata.getRange("A1:F1").values = [[
  "job_nm",
  "job_type",
  "comment1",
  "comment2",
  "comment3",
]];
metadata.getRange("A2:E6").values = [
  ["job_extract_user_001", "extract", "用户数据抽取", "", ""],
  ["job_clean_user_011", "clean", "用户数据清洗", "", ""],
  ["job_transform_user_profile_021", "transform", "用户画像加工", "", ""],
  ["job_aggregate_user_daily_031", "aggregate", "用户日汇总", "", ""],
  ["job_report_user_growth_041", "report", "用户增长报表", "", ""],
];

seq.getRange("A1:B1").values = [["job_nm", "pre_job"]];
seq.getRange("A2:B5").values = [
  ["job_clean_user_011", "job_extract_user_001"],
  ["job_transform_user_profile_021", "job_clean_user_011"],
  ["job_aggregate_user_daily_031", "job_transform_user_profile_021"],
  ["job_report_user_growth_041", "job_aggregate_user_daily_031"],
];

for (const sheet of [metadata, seq]) {
  const used = sheet.getUsedRange();
  used.format.font = { name: "Microsoft YaHei", size: 10, color: "#202938" };
  used.format.borders = { preset: "all", style: "thin", color: "#D8DEE8" };
  sheet.getRange("A1:Z1").format = {
    fill: "#DCEBFA",
    font: { bold: true, color: "#202938" },
  };
  sheet.freezePanes.freezeRows(1);
}

metadata.getRange("A:A").format.columnWidth = 34;
metadata.getRange("B:B").format.columnWidth = 22;
metadata.getRange("C:E").format.columnWidth = 26;
seq.getRange("A:B").format.columnWidth = 34;

const metadataTable = metadata.tables.add("A1:E6", true, "job_metadata_table");
metadataTable.style = "TableStyleMedium2";
const seqTable = seq.tables.add("A1:B5", true, "job_seq_table");
seqTable.style = "TableStyleMedium2";

const xlsx = await SpreadsheetFile.exportXlsx(workbook);
await xlsx.save(`${outputDir}/job_config_template.xlsx`);

const inspect = await workbook.inspect({
  kind: "sheet,table",
  maxChars: 2000,
});
console.log(inspect.ndjson);
