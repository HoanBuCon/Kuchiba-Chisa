"""${message}

Reversibility: <reversible|conditional|restore-only> - <effect of downgrade, lock impact>
Revision ID: ${up_revision}
Revises: ${down_revision | comma,n}
Create Date: ${create_date}

"""

from alembic import op
import sqlalchemy as sa
% if imports:
${imports}
% endif

# revision identifiers, used by Alembic.
revision = ${repr(up_revision)}
down_revision = ${repr(down_revision)}
branch_labels = ${repr(branch_labels)}
depends_on = ${repr(depends_on)}

def upgrade() -> None:
% if upgrades:
${upgrades}
% else:
    pass
% endif

def downgrade() -> None:
% if downgrades:
${downgrades}
% else:
    pass
% endif