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
  "project",
  "job_nm",
  "job_type",
  "comment1",
  "comment2",
  "comment3",
]];
metadata.getRange("A2:F6").values = [
  ["test", "job_extract_user_001", 1, "用户数据抽取", "", ""],
  ["test", "job_clean_user_011", 2, "用户数据清洗", "", ""],
  ["test", "job_transform_user_profile_021", 3, "用户画像加工", "", ""],
  ["test", "job_aggregate_user_daily_031", 4, "用户日汇总", "", ""],
  ["test", "job_report_user_growth_041", 5, "用户增长报表", "", ""],
];

seq.getRange("A1:C1").values = [["project", "job_nm", "pre_job"]];
seq.getRange("A2:C5").values = [
  ["test", "job_clean_user_011", "job_extract_user_001"],
  ["test", "job_transform_user_profile_021", "job_clean_user_011"],
  ["test", "job_aggregate_user_daily_031", "job_transform_user_profile_021"],
  ["test", "job_report_user_growth_041", "job_aggregate_user_daily_031"],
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

metadata.getRange("A:F").format.columnWidth = 22;
metadata.getRange("B:B").format.columnWidth = 34;
metadata.getRange("D:F").format.columnWidth = 26;
seq.getRange("A:C").format.columnWidth = 28;
seq.getRange("B:C").format.columnWidth = 34;
metadata.getRange("C2:C2000").dataValidation = {
  rule: { type: "list", values: ["1", "2", "3", "4", "5"] },
};

const metadataTable = metadata.tables.add("A1:F6", true, "job_metadata_table");
metadataTable.style = "TableStyleMedium2";
const seqTable = seq.tables.add("A1:C5", true, "job_seq_table");
seqTable.style = "TableStyleMedium2";

const xlsx = await SpreadsheetFile.exportXlsx(workbook);
await xlsx.save(`${outputDir}/job_config_template.xlsx`);

const inspect = await workbook.inspect({
  kind: "sheet,table",
  maxChars: 2000,
});
console.log(inspect.ndjson);
